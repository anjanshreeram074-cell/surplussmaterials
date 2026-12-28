"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const { user, refresh } = useAuth();
  const [form, setForm] = useState({ name: "", phone: "", email: "", password1: "", password2: "" });
  const [errors, setErrors] = useState({});
  const [topError, setTopError] = useState("");
  const [emailStatus, setEmailStatus] = useState(null);
  const [checkingEmail, setCheckingEmail] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const handledRedirectRef = useRef(false);

  useEffect(() => {
    if (user && !submitting && !handledRedirectRef.current) {
      router.replace(user.is_email_verified ? "/" : "/verify-email");
    }
  }, [user, submitting, router]);

  async function verifyEmailSyntaxAndDomain(rawEmail) {
    const clean = (rawEmail || "").trim();
    if (!clean) {
      setEmailStatus(null);
      return true;
    }
    setCheckingEmail(true);
    try {
      const res = await apiFetch("/api/auth/check-email/", {
        method: "POST",
        body: JSON.stringify({ email: clean }),
      });
      if (!res.ok) {
        const msg = res.data?.error || "Enter a real, active email address.";
        setEmailStatus({ valid: false, message: msg });
        setErrors((prev) => ({ ...prev, email: [msg] }));
        return false;
      }
      setEmailStatus({ valid: true, message: "Real email domain verified. A 6-digit OTP will be sent." });
      setErrors((prev) => {
        const copy = { ...prev };
        delete copy.email;
        return copy;
      });
      return true;
    } catch (_err) {
      return true;
    } finally {
      setCheckingEmail(false);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setErrors({});
    setTopError("");
    setSubmitting(true);
    try {
      const emailOk = await verifyEmailSyntaxAndDomain(form.email);
      if (!emailOk) {
        setSubmitting(false);
        return;
      }
      const res = await apiFetch("/api/auth/register/", {
        method: "POST",
        body: JSON.stringify(form),
      });
      if (!res.ok) {
        setErrors(res.data?.errors || {});
        setTopError(res.data?.errors?.__all__?.[0] || res.data?.error || "Registration failed.");
        return;
      }
      handledRedirectRef.current = true;
      if (typeof window !== "undefined") {
        if (res.data?.delivery_warning) {
          window.sessionStorage.setItem("bb_email_warn", res.data.delivery_warning);
        } else {
          window.sessionStorage.removeItem("bb_email_warn");
        }
      }
      await refresh();
      const dest = res.data?.next || "/verify-email";
      const targetUrl =
        res.data?.delivery_warning && dest === "/verify-email"
          ? `${dest}?warn=${encodeURIComponent(res.data.delivery_warning)}`
          : dest;
      router.replace(targetUrl);
    } catch (_err) {
      setTopError("Network error during registration.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AppShell title="Create account">
      <section className="auth-wrap">
        <div className="card">
          <p className="eyebrow">JOIN BUILDBACK</p>
          <h2 className="card-title" style={{ fontSize: "24px" }}>
            Create your account
          </h2>
          <p className="label-muted" style={{ margin: "0.35rem 0 1.25rem" }}>
            Create your account first, then choose whether you want to buy or sell materials.
          </p>

          {topError && (
            <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
              {topError}
            </div>
          )}

          <form onSubmit={handleSubmit} className="form-grid" noValidate>
            <div>
              <label htmlFor="reg-name">Full Name</label>
              <input
                id="reg-name"
                type="text"
                autoComplete="name"
                placeholder="Full name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
              {errors.name && <p className="field-error">{errors.name[0]}</p>}
            </div>

            <div className="form-row-2">
              <div>
                <label htmlFor="reg-phone">Phone / WhatsApp</label>
                <input
                  id="reg-phone"
                  type="text"
                  autoComplete="tel"
                  placeholder="+91 98765 43210"
                  value={form.phone}
                  onChange={(e) => setForm({ ...form, phone: e.target.value })}
                />
                {errors.phone && <p className="field-error">{errors.phone[0]}</p>}
              </div>

              <div>
                <label htmlFor="reg-email">Email</label>
                <div style={{ display: "flex", gap: "0.45rem" }}>
                  <input
                    id="reg-email"
                    type="email"
                    autoComplete="email"
                    placeholder="you@gmail.com"
                    value={form.email}
                    onChange={(e) => {
                      setForm({ ...form, email: e.target.value });
                      setEmailStatus(null);
                    }}
                    onBlur={(e) => verifyEmailSyntaxAndDomain(e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={checkingEmail || !form.email.trim()}
                    onClick={() => verifyEmailSyntaxAndDomain(form.email)}
                  >
                    {checkingEmail ? "..." : "Check"}
                  </button>
                </div>
                {emailStatus?.valid ? (
                  <p className="field-hint" style={{ color: "var(--green)", marginTop: "0.25rem" }}>
                    {emailStatus.message}
                  </p>
                ) : null}
                {errors.email && <p className="field-error">{errors.email[0]}</p>}
              </div>
            </div>

            <div className="form-row-2">
              <div>
                <label htmlFor="reg-p1">Password</label>
                <input
                  id="reg-p1"
                  type="password"
                  autoComplete="new-password"
                  placeholder="Create a password"
                  value={form.password1}
                  onChange={(e) => setForm({ ...form, password1: e.target.value })}
                />
                {errors.password1 && <p className="field-error">{errors.password1[0]}</p>}
              </div>

              <div>
                <label htmlFor="reg-p2">Confirm Password</label>
                <input
                  id="reg-p2"
                  type="password"
                  autoComplete="new-password"
                  placeholder="Repeat password"
                  value={form.password2}
                  onChange={(e) => setForm({ ...form, password2: e.target.value })}
                />
                {errors.password2 && <p className="field-error">{errors.password2[0]}</p>}
              </div>
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
              {submitting ? "Creating account..." : "Create Account"}
            </button>
          </form>

          <p className="label-muted" style={{ margin: "1.15rem 0 0", textAlign: "center" }}>
            Already have an account?{" "}
            <Link href="/login" style={{ color: "var(--text)", fontWeight: 500 }}>
              Sign in
            </Link>
          </p>
        </div>
      </section>
    </AppShell>
  );
}
