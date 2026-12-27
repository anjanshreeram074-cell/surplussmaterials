"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import CategoryPlaceholder from "@/components/CategoryPlaceholder";
import { requestBrowserGps } from "@/components/MapWidget";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";

export default function MyListingsPage() {
  const router = useRouter();
  const { user, loading: authLoading, config, refresh } = useAuth();

  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [dashboard, setDashboard] = useState({
    total_count: 0,
    active_count: 0,
    sold_count: 0,
    review_count: 0,
    pending_owner_count: 0,
    pending_verify_count: 0,
    active_value: 0,
    avg_discount: 0,
    unacknowledged_sales_count: 0,
    total_units_sold: 0,
  });
  const [recentPurchases, setRecentPurchases] = useState([]);
  const [ackBusy, setAckBusy] = useState(false);
  const [results, setResults] = useState([]);
  const [pages, setPages] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");
  const [actionBusyId, setActionBusyId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);

  // Protected Construction Sites state
  const [sites, setSites] = useState([]);
  const [siteName, setSiteName] = useState("");
  const [siteAddress, setSiteAddress] = useState("");
  const [sitePermitRef, setSitePermitRef] = useState("");
  const [siteLat, setSiteLat] = useState("");
  const [siteLng, setSiteLng] = useState("");
  const [siteRadius, setSiteRadius] = useState("100");
  const [sitePin, setSitePin] = useState("");
  const [siteBusy, setSiteBusy] = useState(false);
  const [siteMsg, setSiteMsg] = useState("");
  const [siteErr, setSiteErr] = useState("");

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login?next=/my-listings");
    }
  }, [authLoading, user, router]);

  const applyResponse = useCallback(
    (res) => {
      setLoading(false);
      if (res.status === 401) {
        router.replace("/login?next=/my-listings");
        return;
      }
      if (!res.ok || !res.data?.ok) {
        setErrorMsg(res.data?.error || "Could not load your listings.");
        return;
      }

      setDashboard(
        res.data.dashboard || {
          total_count: 0,
          active_count: 0,
          sold_count: 0,
          review_count: 0,
          pending_owner_count: 0,
          pending_verify_count: 0,
          active_value: 0,
          avg_discount: 0,
          unacknowledged_sales_count: 0,
          total_units_sold: 0,
        }
      );
      setRecentPurchases(res.data.recent_purchases || []);
      setResults(res.data.results || []);
      setPages(res.data.pages || 1);
      setHasNext(Boolean(res.data.has_next));
      setHasPrevious(Boolean(res.data.has_previous));
    },
    [router]
  );

  const loadListings = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setErrorMsg("");
    const res = await apiFetch(`/api/my-listings/?status=${statusFilter}&page=${page}`);
    applyResponse(res);
  }, [user, statusFilter, page, applyResponse]);

  useEffect(() => {
    if (!user) return;
    let active = true;
    apiFetch(`/api/my-listings/?status=${statusFilter}&page=${page}`).then((res) => {
      if (active) applyResponse(res);
    });
    apiFetch("/api/sites/").then((res) => {
      if (active && res.ok && res.data?.ok) {
        setSites(res.data.sites || []);
      }
    });
    return () => {
      active = false;
    };
  }, [user, statusFilter, page, applyResponse]);

  const effectiveSiteLat = siteLat !== "" ? siteLat : String(config?.default_location?.lat ?? 12.9716);
  const effectiveSiteLng = siteLng !== "" ? siteLng : String(config?.default_location?.lng ?? 77.5946);
  const effectiveSiteAddress = siteAddress !== "" ? siteAddress : config?.default_location?.address || "";

  const handleUseSiteGps = async () => {
    setSiteErr("");
    try {
      const coords = await requestBrowserGps();
      setSiteLat(coords.lat.toFixed(6));
      setSiteLng(coords.lng.toFixed(6));
    } catch (err) {
      setSiteErr(err.message || "Could not read GPS location.");
    }
  };

  const handleCreateSite = async (e) => {
    e.preventDefault();
    setSiteErr("");
    setSiteMsg("");
    if (!siteName.trim() || sitePin.trim().length < 4 || sitePermitRef.trim().length < 4) {
      setSiteErr("Enter a site name, a 4+ char Building Permit/RERA ref, and a 4+ char Site PIN.");
      return;
    }
    setSiteBusy(true);
    const res = await apiFetch("/api/sites/", {
      method: "POST",
      body: JSON.stringify({
        site_name: siteName.trim(),
        address: effectiveSiteAddress.trim(),
        permit_ref: sitePermitRef.trim(),
        lat: Number(effectiveSiteLat),
        lng: Number(effectiveSiteLng),
        radius_meters: Math.min(300, Math.max(50, Number(siteRadius) || 100)),
        site_pin: sitePin.trim(),
      }),
    });
    setSiteBusy(false);
    if (!res.ok || !res.data?.ok) {
      setSiteErr(res.data?.error || "Could not protect construction site.");
      return;
    }
    setSites((prev) => [res.data.site, ...prev]);
    setSiteName("");
    setSitePermitRef("");
    setSitePin("");
    const qCount = Number(res.data.quarantined_existing_count || 0);
    setSiteMsg(
      qCount > 0
        ? `Site "${res.data.site.site_name}" is now protected with your Site PIN, and ${qCount} unauthorized listing(s) in this plot were moved under review.`
        : `Site "${res.data.site.site_name}" is now geofence-protected with your Site PIN.`
    );
  };

  const handleRemoveSite = async (siteId) => {
    const res = await apiFetch(`/api/sites/${siteId}/delete/`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    if (res.ok && res.data?.ok) {
      setSites((prev) => prev.filter((s) => s.id !== siteId));
    }
  };

  const handleAcknowledgeSales = async () => {
    setAckBusy(true);
    const res = await apiFetch("/api/my-listings/acknowledge-sales/", {
      method: "POST",
      body: JSON.stringify({}),
    });
    setAckBusy(false);
    if (res.ok && res.data?.ok) {
      setDashboard((prev) => ({ ...prev, unacknowledged_sales_count: 0 }));
      setRecentPurchases((prev) => prev.map((p) => ({ ...p, seller_acknowledged: true })));
    }
  };

  const handleMarkSold = async (materialId) => {
    setActionBusyId(materialId);
    const res = await apiFetch(`/api/materials/${materialId}/mark-sold/`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    setActionBusyId(null);
    if (res.ok && res.data?.ok) {
      await Promise.all([loadListings(), refresh()]);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setActionBusyId(deleteTarget.id);
    const res = await apiFetch(`/api/materials/${deleteTarget.id}/delete/`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    setActionBusyId(null);
    setDeleteTarget(null);
    if (res.ok && res.data?.ok) {
      await Promise.all([loadListings(), refresh()]);
    }
  };

  if (authLoading || !user) {
    return (
      <AppShell title="My listings" greeting="Seller workspace">
        <div className="state-box">Checking authentication...</div>
      </AppShell>
    );
  }

  const currency = config?.currency_symbol || "₹";

  return (
    <AppShell title="My listings" greeting={`Seller overview for ${user.name}`} badge="Inventory">
      <div className="dash-stack">
        <section className="kpi-grid" aria-label="Seller summary metrics">
          <article className="card card--lime kpi-card">
            <div className="kpi-card-top">
              <span>Active Listings</span>
            </div>
            <div className="big-metric">
              {dashboard.active_count}
              <span className="big-metric-unit">live</span>
            </div>
            <div>
              <span className="delta-pill delta-pill--lime">Visible within 20 km</span>
            </div>
          </article>

          <article className="card kpi-card">
            <div className="kpi-card-top">
              <span>Marked Sold</span>
            </div>
            <div className="big-metric">
              {dashboard.sold_count}
              <span className="big-metric-unit">closed</span>
            </div>
            <div>
              <span className="delta-pill delta-pill--ochre">Completed deals</span>
            </div>
          </article>

          <article className="card kpi-card">
            <div className="kpi-card-top">
              <span>Inventory Value</span>
            </div>
            <div className="big-metric">
              {currency}
              {Math.round(dashboard.active_value || 0)}
            </div>
            <div>
              <span className="delta-pill delta-pill--green">Active asking total</span>
            </div>
          </article>

          <article className="card kpi-card">
            <div className="kpi-card-top">
              <span>Avg. Discount</span>
            </div>
            <div className="big-metric">{dashboard.avg_discount || 0}%</div>
            <div>
              <span className="delta-pill delta-pill--green">Below retail</span>
            </div>
          </article>
        </section>

        {recentPurchases.length > 0 ? (
          <section className="card card--cream" aria-labelledby="buyer-updates-heading">
            <div className="card-head">
              <div>
                <p className="eyebrow">LIVE QUANTITY UPDATES</p>
                <h2 className="card-title" id="buyer-updates-heading">
                  Buyer Purchase Updates
                  {dashboard.unacknowledged_sales_count > 0
                    ? ` (${dashboard.unacknowledged_sales_count} new)`
                    : ""}
                </h2>
              </div>
              {dashboard.unacknowledged_sales_count > 0 ? (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={ackBusy}
                  onClick={handleAcknowledgeSales}
                >
                  {ackBusy ? "Saving..." : "Mark Updates Seen"}
                </button>
              ) : (
                <span className="delta-pill delta-pill--green">All caught up</span>
              )}
            </div>

            <div style={{ display: "grid", gap: "0.55rem" }}>
              {recentPurchases.map((p) => (
                <div
                  key={p.id}
                  className="inner-block"
                  style={{
                    background: "#fff",
                    border: !p.seller_acknowledged ? "1px solid var(--green)" : "1px solid var(--line)",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "0.75rem",
                    flexWrap: "wrap",
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: "14px" }}>
                      {p.buyer_name} bought {p.quantity_bought} out of {p.initial_quantity} {p.unit} of{" "}
                      <Link href={`/materials/${p.material_id}`}>{p.material_name}</Link>
                    </div>
                    <div className="label-muted" style={{ fontSize: "12px" }}>
                      Remaining stock: {p.remaining_after} {p.unit} &bull; Order value: {currency}
                      {p.total_amount}
                      {p.buyer_phone ? ` • Buyer phone: ${p.buyer_phone}` : ""}
                      {p.note ? ` • Note: ${p.note}` : ""}
                    </div>
                  </div>
                  {!p.seller_acknowledged ? (
                    <span className="delta-pill delta-pill--green">New</span>
                  ) : (
                    <span className="pill pill--soft">Seen</span>
                  )}
                </div>
              ))}
            </div>
          </section>
        ) : null}

        <div className="browse-toolbar">
          <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }} role="navigation" aria-label="Filter listings by status">
            <button
              type="button"
              className={`btn btn-sm ${statusFilter === "all" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => {
                setStatusFilter("all");
                setPage(1);
              }}
            >
              All ({dashboard.total_count})
            </button>
            <button
              type="button"
              className={`btn btn-sm ${statusFilter === "available" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => {
                setStatusFilter("available");
                setPage(1);
              }}
            >
              Available ({dashboard.active_count})
            </button>
            <button
              type="button"
              className={`btn btn-sm ${statusFilter === "sold" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => {
                setStatusFilter("sold");
                setPage(1);
              }}
            >
              Sold ({dashboard.sold_count})
            </button>
            {dashboard.pending_owner_count > 0 ? (
              <button
                type="button"
                className={`btn btn-sm ${statusFilter === "pending_owner" ? "btn-primary" : "btn-secondary"}`}
                onClick={() => {
                  setStatusFilter("pending_owner");
                  setPage(1);
                }}
              >
                Pending Owner ({dashboard.pending_owner_count})
              </button>
            ) : null}
            {dashboard.pending_verify_count > 0 ? (
              <button
                type="button"
                className={`btn btn-sm ${statusFilter === "pending_verify" ? "btn-primary" : "btn-secondary"}`}
                onClick={() => {
                  setStatusFilter("pending_verify");
                  setPage(1);
                }}
              >
                Pending Proof ({dashboard.pending_verify_count})
              </button>
            ) : null}
            {dashboard.review_count > 0 ? (
              <button
                type="button"
                className={`btn btn-sm ${statusFilter === "under_review" ? "btn-primary" : "btn-secondary"}`}
                onClick={() => {
                  setStatusFilter("under_review");
                  setPage(1);
                }}
              >
                Under Review ({dashboard.review_count})
              </button>
            ) : null}
          </div>

          <Link href="/sell" className="btn btn-primary btn-sm">
            + Post Material
          </Link>
        </div>

        {errorMsg ? (
          <div className="state-box">
            <p>{errorMsg}</p>
            <button type="button" className="btn btn-primary btn-sm" onClick={loadListings}>
              Retry
            </button>
          </div>
        ) : null}

        {loading ? (
          <div className="state-box">Loading your listings...</div>
        ) : results.length > 0 ? (
          <>
            <div className="my-listings-list">
              {results.map((mat) => (
                <article className="my-listing-row" key={mat.id}>
                  <Link href={`/materials/${mat.id}`} className="my-listing-thumb">
                    {mat.display_image_url ? (
                      <img src={mat.display_image_url} alt={mat.name} loading="lazy" />
                    ) : (
                      <CategoryPlaceholder category={mat.category} compact />
                    )}
                  </Link>

                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                      <span
                        className={`status-pill ${
                          mat.status === "available"
                            ? "status-pill--available"
                            : mat.status === "pending_owner" || mat.status === "pending_verify"
                            ? "delta-pill--ochre"
                            : "status-pill--sold"
                        }`}
                      >
                        {mat.status_display}
                      </span>
                      <span className={`cond-chip cond-chip--${mat.condition.toLowerCase()}`}>
                        {mat.condition}
                      </span>
                      <span className="label-muted">{mat.category_display}</span>
                    </div>
                    <h2 className="card-title" style={{ margin: "0.35rem 0 0.2rem" }}>
                      <Link href={`/materials/${mat.id}`}>{mat.name}</Link>
                    </h2>
                    <p className="label-muted" style={{ margin: 0 }}>
                      <strong style={{ color: "var(--text)" }}>
                        {currency}
                        {Math.round(mat.selling_price)}
                      </strong>{" "}
                      for {mat.quantity} {mat.unit}
                      {mat.sold_quantity > 0
                        ? ` (${mat.sold_quantity} / ${mat.initial_quantity} ${mat.unit} bought • ${mat.remaining_quantity} remaining)`
                        : ""}{" "}
                      ({currency}
                      {mat.unit_selling_price}/{mat.unit} &bull; {mat.savings_percent}% off) &bull; Posted{" "}
                      {mat.created_at
                        ? new Date(mat.created_at).toLocaleDateString("en-IN", {
                            day: "2-digit",
                            month: "short",
                            year: "numeric",
                          })
                        : "-"}
                    </p>
                    {mat.location?.address ? (
                      <p className="label-muted" style={{ margin: "0.2rem 0 0" }}>
                        Pickup:{" "}
                        {mat.location.address.length > 64
                          ? `${mat.location.address.slice(0, 61)}...`
                          : mat.location.address}
                      </p>
                    ) : null}
                  </div>

                  <div className="my-listing-actions">
                    <Link href={`/materials/${mat.id}/edit`} className="btn btn-secondary btn-sm">
                      Edit
                    </Link>
                    {mat.status === "available" ? (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={actionBusyId === mat.id}
                        onClick={() => handleMarkSold(mat.id)}
                      >
                        Mark Sold
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={actionBusyId === mat.id}
                      onClick={() => setDeleteTarget(mat)}
                    >
                      Delete
                    </button>
                  </div>
                </article>
              ))}
            </div>

            {pages > 1 ? (
              <nav className="pagination" aria-label="My listings pagination">
                {hasPrevious ? (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                  >
                    &larr; Previous
                  </button>
                ) : null}
                <span className="label-muted">
                  Page {page} of {pages}
                </span>
                {hasNext ? (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setPage((p) => p + 1)}
                  >
                    Next &rarr;
                  </button>
                ) : null}
              </nav>
            ) : null}
          </>
        ) : (
          <div className="state-box">
            <h2 className="card-title" style={{ marginBottom: "0.4rem" }}>
              No listings in this view
            </h2>
            <p className="label-muted" style={{ margin: "0 auto 1rem", maxWidth: "420px" }}>
              Post leftover tiles, cement, bricks, steel, or pipes so buyers within 20 km can find and collect
              them.
            </p>
            <Link href="/sell" className="btn btn-primary btn-sm">
              Post Your First Listing
            </Link>
          </div>
        )}

        <section className="card" aria-labelledby="protected-sites-heading">
          <div className="card-head">
            <div>
              <p className="eyebrow">SITE ANTI-MISUSE LOCK</p>
              <h2 className="card-title" id="protected-sites-heading">
                Protected Construction Sites
              </h2>
            </div>
            <span className="pill pill--soft">{sites.length} active lock{sites.length === 1 ? "" : "s"}</span>
          </div>
          <p className="label-muted" style={{ margin: "0 0 1rem" }}>
            Register your construction plot (50–300 m radius) with a permit/RERA reference and Site Authorization PIN.
            Overlapping claims are blocked, and verified neighbors on their own plots remain unaffected.
          </p>

          {!user.is_email_verified ? (
            <div className="inner-block" style={{ marginBottom: "1rem", background: "#fdf4e8", border: "1px solid var(--ochre)" }}>
              <strong>Email verification required:</strong>{" "}
              <Link href="/verify-email?next=/my-listings">Verify {user.email} via 6-digit OTP</Link> before registering
              a protected construction site.
            </div>
          ) : null}

          {user.is_seller ? (
            <form className="form-grid" onSubmit={handleCreateSite} style={{ marginBottom: "1rem" }}>
              <div className="form-row-2">
                <div>
                  <label htmlFor="site-name-input">Construction Site Name</label>
                  <input
                    id="site-name-input"
                    type="text"
                    value={siteName}
                    onChange={(e) => setSiteName(e.target.value)}
                    placeholder="e.g. Prestige Lakeside - Block B"
                    required
                  />
                </div>
                <div>
                  <label htmlFor="site-permit-input">Building Permit / RERA / Work-Order Ref</label>
                  <input
                    id="site-permit-input"
                    type="text"
                    value={sitePermitRef}
                    onChange={(e) => setSitePermitRef(e.target.value)}
                    placeholder="e.g. RERA-KA-2026-8812"
                    required
                  />
                </div>
              </div>

              <div className="form-row-2">
                <div>
                  <label htmlFor="site-pin-input">Site Authorization PIN (min 4 chars)</label>
                  <input
                    id="site-pin-input"
                    type="password"
                    value={sitePin}
                    onChange={(e) => setSitePin(e.target.value)}
                    placeholder="Secret PIN for authorized staff only"
                    required
                  />
                </div>
                <div>
                  <label htmlFor="site-radius-input">Plot Protection Radius (50–300 m)</label>
                  <input
                    id="site-radius-input"
                    type="number"
                    min="50"
                    max="300"
                    value={siteRadius}
                    onChange={(e) => setSiteRadius(e.target.value)}
                  />
                </div>
              </div>

              <div>
                <label htmlFor="site-addr-input">Site Address / Area</label>
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  <input
                    id="site-addr-input"
                    type="text"
                    value={effectiveSiteAddress}
                    onChange={(e) => setSiteAddress(e.target.value)}
                    placeholder="Area or street"
                  />
                  <button type="button" className="btn btn-secondary btn-sm" onClick={handleUseSiteGps}>
                    GPS
                  </button>
                </div>
              </div>

              <div className="form-row-2">
                <div>
                  <label htmlFor="site-lat-input">Latitude</label>
                  <input
                    id="site-lat-input"
                    type="number"
                    step="0.000001"
                    value={effectiveSiteLat}
                    onChange={(e) => setSiteLat(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label htmlFor="site-lng-input">Longitude</label>
                  <input
                    id="site-lng-input"
                    type="number"
                    step="0.000001"
                    value={effectiveSiteLng}
                    onChange={(e) => setSiteLng(e.target.value)}
                    required
                  />
                </div>
              </div>

              {siteErr ? <p className="field-error">{siteErr}</p> : null}
              {siteMsg ? (
                <p style={{ margin: 0, fontSize: "13px", fontWeight: 600, color: "var(--green)" }}>{siteMsg}</p>
              ) : null}

              <div>
                <button type="submit" className="btn btn-primary btn-sm" disabled={siteBusy}>
                  {siteBusy ? "Protecting..." : "Protect Construction Site"}
                </button>
              </div>
            </form>
          ) : (
            <p className="label-muted" style={{ margin: "0 0 1rem" }}>
              Switch to a Seller account in <Link href="/choose-role">Role Settings</Link> to register protected sites.
            </p>
          )}

          {sites.length > 0 ? (
            <div style={{ display: "grid", gap: "0.6rem" }}>
              {sites.map((s) => (
                <div
                  key={s.id}
                  className="inner-block"
                  style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: "14px" }}>{s.site_name}</div>
                    <div className="label-muted" style={{ fontSize: "12px" }}>
                      {s.address || `${s.lat.toFixed(4)}, ${s.lng.toFixed(4)}`} &bull; Plot radius: {s.radius_meters} m
                      {s.permit_ref ? ` • Ref: ${s.permit_ref}` : ""}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => handleRemoveSite(s.id)}
                  >
                    Remove Lock
                  </button>
                </div>
              ))}
            </div>
          ) : null}
        </section>
      </div>

      {deleteTarget ? (
        <div
          className="modal-overlay"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-modal-title"
          onClick={(e) => {
            if (e.target === e.currentTarget) setDeleteTarget(null);
          }}
        >
          <div className="modal-card">
            <p className="eyebrow">CONFIRM REMOVAL</p>
            <h2 id="delete-modal-title" className="card-title" style={{ marginBottom: "0.4rem" }}>
              Delete Listing?
            </h2>
            <p className="label-muted" style={{ margin: "0 0 1.25rem" }}>
              This will permanently remove &ldquo;{deleteTarget.name}&rdquo; and its pickup pin.
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.65rem" }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setDeleteTarget(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={handleConfirmDelete}
                disabled={actionBusyId === deleteTarget.id}
              >
                {actionBusyId === deleteTarget.id ? "Deleting..." : "Delete Permanently"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </AppShell>
  );
}
