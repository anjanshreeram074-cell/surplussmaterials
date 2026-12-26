"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import CategoryPlaceholder from "@/components/CategoryPlaceholder";
import { apiFetch } from "@/lib/api";

export default function OwnerApprovalPage() {
  const params = useParams();
  const token = typeof params?.token === "string" ? params.token : "";

  const [loading, setLoading] = useState(true);
  const [approval, setApproval] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [resultMsg, setResultMsg] = useState("");

  const applyApprovalResponse = useCallback((res) => {
    setLoading(false);
    if (!res.ok || !res.data?.ok) {
      setError(res.data?.error || "Owner approval link is invalid or unavailable.");
      return;
    }
    setApproval(res.data.approval);
  }, []);

  useEffect(() => {
    if (!token) return;
    let active = true;
    apiFetch(`/api/owner-approval/${encodeURIComponent(token)}/`).then((res) => {
      if (active) applyApprovalResponse(res);
    });
    return () => {
      active = false;
    };
  }, [token, applyApprovalResponse]);

  async function handleDecision(decision) {
    setError("");
    setResultMsg("");
    setBusy(true);
    try {
      const res = await apiFetch(`/api/owner-approval/${encodeURIComponent(token)}/`, {
        method: "POST",
        body: JSON.stringify({
          decision,
          decision_note: note.trim(),
        }),
      });
      if (!res.ok || !res.data?.ok) {
        setError(res.data?.error || "Could not record your decision.");
        return;
      }
      setResultMsg(res.data.message || "Decision recorded.");
      const refreshed = await apiFetch(`/api/owner-approval/${encodeURIComponent(token)}/`);
      applyApprovalResponse(refreshed);
    } catch (_err) {
      setError("Network error while submitting your decision.");
    } finally {
      setBusy(false);
    }
  }

  const mat = approval?.material;

  return (
    <AppShell title="Property / Site Owner Approval" greeting="Anti-misuse verification">
      <section className="auth-wrap" style={{ maxWidth: "740px" }}>
        {loading ? (
          <div className="state-box">Loading approval request...</div>
        ) : error && !approval ? (
          <div className="card">
            <div className="alert-inline" role="alert">
              {error}
            </div>
            <div style={{ marginTop: "1rem" }}>
              <Link href="/login" className="btn btn-secondary btn-sm">
                Go to BuildBack
              </Link>
            </div>
          </div>
        ) : approval ? (
          <div className="card" style={{ display: "grid", gap: "1rem" }}>
            <div>
              <p className="eyebrow">OWNER AUTHORIZATION CHECK</p>
              <h2 className="card-title" style={{ fontSize: "23px" }}>
                Did you authorize this material listing?
              </h2>
              <p className="label-muted" style={{ margin: "0.35rem 0 0" }}>
                <strong>{approval.uploader?.name}</strong> ({approval.uploader?.email}
                {approval.uploader?.phone ? `, ${approval.uploader.phone}` : ""}) submitted materials photographed at a
                house or site listing you (<strong>{approval.owner_name}</strong>) as the owner. Until approved, this
                listing stays hidden from buyers.
              </p>
            </div>

            {error ? (
              <div className="alert-inline" role="alert">
                {error}
              </div>
            ) : null}

            {resultMsg ? (
              <div
                className="inner-block"
                role="status"
                style={{ background: "#edf7ed", border: "1px solid var(--green)", color: "var(--green)" }}
              >
                {resultMsg}
              </div>
            ) : null}

            {mat ? (
              <div className="inner-block" style={{ display: "grid", gap: "0.75rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem", flexWrap: "wrap" }}>
                  <div>
                    <p className="eyebrow" style={{ marginBottom: "0.15rem" }}>
                      {mat.category_display} &bull; {mat.location_context_display}
                    </p>
                    <h3 className="card-title" style={{ margin: 0 }}>
                      {mat.name}
                    </h3>
                  </div>
                  <span className="pill pill--soft">{approval.status_display}</span>
                </div>

                <div className="label-muted" style={{ fontSize: "13px" }}>
                  Quantity: <strong>{mat.quantity} {mat.unit}</strong> &bull; Asking Price:{" "}
                  <strong>₹{mat.selling_price}</strong>
                  {mat.location?.address ? ` • Pickup Area: ${mat.location.address}` : ""}
                </div>

                {mat.images?.length > 0 ? (
                  <div className="thumb-grid">
                    {mat.images.map((img, i) => (
                      <div className="thumb-item" key={img.id || i}>
                        <img src={img.url} alt={`Submitted material photo ${i + 1}`} />
                      </div>
                    ))}
                  </div>
                ) : (
                  <div style={{ maxWidth: "240px" }}>
                    <CategoryPlaceholder category={mat.category} compact />
                  </div>
                )}
              </div>
            ) : null}

            {approval.status === "pending" && !approval.is_expired ? (
              <div className="form-grid">
                <div>
                  <label htmlFor="owner-decision-note">Optional Note (e.g. Gate pass instructions or reason for rejection)</label>
                  <input
                    id="owner-decision-note"
                    type="text"
                    maxLength={250}
                    placeholder="Optional note for BuildBack audit log"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                  />
                </div>

                <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy}
                    onClick={() => handleDecision("approve")}
                  >
                    {busy ? "Saving..." : "Approve & Publish Listing"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger"
                    disabled={busy}
                    onClick={() => handleDecision("reject")}
                  >
                    Reject as Unauthorized Misuse
                  </button>
                </div>
              </div>
            ) : (
              <div className="inner-block">
                <strong>Current status:</strong>{" "}
                {approval.is_expired && approval.status === "pending" ? "Expired" : approval.status_display}
                {approval.decision_note ? ` — ${approval.decision_note}` : ""}
              </div>
            )}
          </div>
        ) : null}
      </section>
    </AppShell>
  );
}
