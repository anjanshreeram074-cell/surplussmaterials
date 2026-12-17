"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import CategoryPlaceholder from "@/components/CategoryPlaceholder";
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
    active_value: 0,
    avg_discount: 0,
  });
  const [results, setResults] = useState([]);
  const [pages, setPages] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");
  const [actionBusyId, setActionBusyId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);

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
          active_value: 0,
          avg_discount: 0,
        }
      );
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
    return () => {
      active = false;
    };
  }, [user, statusFilter, page, applyResponse]);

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
                          mat.status === "available" ? "status-pill--available" : "status-pill--sold"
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
                      for {mat.quantity} {mat.unit} ({currency}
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
