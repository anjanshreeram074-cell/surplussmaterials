"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import AppShell from "@/components/AppShell";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";

export default function ChooseRolePage() {
  const router = useRouter();
  const { user, refresh } = useAuth();
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function selectRole(role) {
    setError("");
    setSaving(true);
    try {
      const res = await apiFetch("/api/auth/choose-role/", {
        method: "POST",
        body: JSON.stringify({ role }),
      });
      if (!res.ok) {
        setError(res.data?.error || "Could not update role.");
        return;
      }
      await refresh();
      router.replace(res.data.redirect || (role === "seller" ? "/sell" : "/browse"));
    } catch (_err) {
      setError("Network error while saving role.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <AppShell title="Choose your role">
      <section className="auth-wrap">
        <div className="card">
          <p className="eyebrow">CHOOSE YOUR PATH</p>
          <h2 className="card-title" style={{ fontSize: "24px" }}>
            What would you like to do?
          </h2>
          <p className="label-muted" style={{ margin: "0.35rem 0 1.25rem" }}>
            Your account is ready, {user?.name}. Choose whether you want to browse and buy materials or post stock to sell.
          </p>

          {error && (
            <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
              {error}
            </div>
          )}

          <div className="role-selector">
            <button type="button" disabled={saving} onClick={() => selectRole("buyer")} className="role-choice-btn">
              <strong>Buy Materials</strong>
              <span className="field-hint">Find nearby surplus &amp; calculate transport savings</span>
              <span style={{ fontSize: "13px", fontWeight: 500 }}>Browse deals &rarr;</span>
            </button>

            <button type="button" disabled={saving} onClick={() => selectRole("seller")} className="role-choice-btn">
              <strong>Sell Materials</strong>
              <span className="field-hint">Post leftover stock &amp; reach buyers within 20 km</span>
              <span style={{ fontSize: "13px", fontWeight: 500 }}>Post surplus &rarr;</span>
            </button>
          </div>
        </div>
      </section>
    </AppShell>
  );
}
