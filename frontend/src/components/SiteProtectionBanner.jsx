"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

export default function SiteProtectionBanner({
  siteProtection,
  siteAuthorizationPin,
  onChangePin,
  pinError = "",
  inputId = "site-auth-pin",
  onSiteRevoked = null,
}) {
  const [showDispute, setShowDispute] = useState(false);
  const [permitRef, setPermitRef] = useState("");
  const [details, setDetails] = useState("");
  const [disputeBusy, setDisputeBusy] = useState(false);
  const [disputeErr, setDisputeErr] = useState("");
  const [disputeMsg, setDisputeMsg] = useState("");

  if (!siteProtection?.protected) return null;

  const handleDispute = async (e) => {
    e.preventDefault();
    if (!siteProtection.site_id) return;
    setDisputeErr("");
    setDisputeMsg("");
    if (permitRef.trim().length < 4) {
      setDisputeErr("Enter your Building Permit, RERA, or Work-Order reference (min 4 characters).");
      return;
    }
    setDisputeBusy(true);
    const res = await apiFetch(`/api/sites/${siteProtection.site_id}/dispute/`, {
      method: "POST",
      body: JSON.stringify({
        claimant_permit_ref: permitRef.trim(),
        details: details.trim(),
      }),
    });
    setDisputeBusy(false);
    if (!res.ok || !res.data?.ok) {
      setDisputeErr(res.data?.error || "Could not submit ownership dispute.");
      return;
    }
    setShowDispute(false);
    setDisputeMsg(res.data.message || "Dispute submitted for review.");
    if (res.data.revoked && onSiteRevoked) {
      onSiteRevoked();
    }
  };

  return (
    <div
      className="inner-block"
      style={{
        border: siteProtection.requires_pin ? "1px solid var(--rust)" : "1px solid var(--green)",
        background: siteProtection.requires_pin ? "#fdf1ed" : "#eef6ef",
      }}
    >
      {siteProtection.is_owner ? (
        <p style={{ margin: 0, fontSize: "13px", fontWeight: 600, color: "var(--green)" }}>
          Protected construction site matched: &ldquo;{siteProtection.site_name}&rdquo; (Owner verified)
        </p>
      ) : (
        <div style={{ display: "grid", gap: "0.55rem" }}>
          <p style={{ margin: 0, fontSize: "13px", fontWeight: 600, color: "var(--rust)" }}>
            Protected construction site detected: &ldquo;{siteProtection.site_name}&rdquo;
          </p>
          <div>
            <label htmlFor={inputId}>Site Authorization PIN (from site owner)</label>
            <input
              id={inputId}
              type="password"
              value={siteAuthorizationPin}
              onChange={(e) => onChangePin(e.target.value)}
              placeholder="Enter 4+ character Site Authorization PIN"
            />
            {pinError ? <p className="field-error">{pinError}</p> : null}
          </div>

          {disputeMsg ? (
            <p style={{ margin: 0, fontSize: "12px", fontWeight: 600, color: "var(--green)" }}>{disputeMsg}</p>
          ) : !showDispute ? (
            <div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowDispute(true)}
              >
                Wrongly locked? Dispute site ownership
              </button>
            </div>
          ) : (
            <div style={{ display: "grid", gap: "0.5rem", paddingTop: "0.4rem", borderTop: "1px solid var(--line)" }}>
              <div>
                <label htmlFor={`${inputId}-dispute-ref`}>Your Building Permit / RERA / Work-Order Ref</label>
                <input
                  id={`${inputId}-dispute-ref`}
                  type="text"
                  value={permitRef}
                  onChange={(e) => setPermitRef(e.target.value)}
                  placeholder="e.g. RERA-KA-2026-4412"
                />
              </div>
              <div>
                <label htmlFor={`${inputId}-dispute-details`}>Details (optional)</label>
                <input
                  id={`${inputId}-dispute-details`}
                  type="text"
                  value={details}
                  onChange={(e) => setDetails(e.target.value)}
                  placeholder="Explain why this plot lock is unauthorized"
                />
              </div>
              {disputeErr ? <p className="field-error">{disputeErr}</p> : null}
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  disabled={disputeBusy}
                  onClick={handleDispute}
                >
                  {disputeBusy ? "Submitting..." : "Submit Site Dispute"}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setShowDispute(false)}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
