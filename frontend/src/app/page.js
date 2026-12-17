"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { useAuth } from "@/components/AuthContext";
import CategoryIcon from "@/components/CategoryIcon";
import CategoryPlaceholder from "@/components/CategoryPlaceholder";
import { apiFetch } from "@/lib/api";

export default function DashboardPage() {
  const { user, config } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!user) return;
    let active = true;
    apiFetch("/api/dashboard/")
      .then((res) => {
        if (!active) return;
        if (res.ok) setData(res.data);
        else setError(res.data?.error || "Unable to load dashboard.");
      })
      .catch(() => {
        if (active) setError("Network error loading dashboard.");
      });
    return () => {
      active = false;
    };
  }, [user]);

  const currency = config.currency_symbol || "₹";
  const stats = data?.stats || {
    listings: 0,
    nearby: 0,
    sellers: 0,
    radius: 20,
    radius_pct: 0,
    avg_savings: 0,
    avg_transport_cost: 0,
    avg_km: 0,
    top_category: "All Categories",
  };
  const categories = data?.categories || [];
  const vehicles = data?.vehicle_breakdown || [];
  const featured = data?.featured_items || [];

  return (
    <AppShell
      title="Marketplace Dashboard"
      greeting={data?.greeting || "Welcome"}
      buyerLocation={data?.buyer_location}
      badge={<span className="pill pill--soft">{stats.nearby} within {stats.radius} km</span>}
    >
      {error && (
        <div className="alert-inline" style={{ marginBottom: "1rem" }}>
          {error}
        </div>
      )}

      <div className="dash-stack">
        <section className="nova-hero" aria-label="BuildBack surplus materials overview">
          <div>
            <p className="eyebrow">HYPERLOCAL SURPLUS &bull; {stats.radius} KM RADIUS</p>
            <h2 className="nova-hero-title">Surplus Materials for Every Build</h2>
            <p className="nova-hero-sub">
              Discover unused tiles, cement, bricks, rebar, and pipes within {stats.radius} km—and verify net transport savings before making a single call.
            </p>
            <div style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap" }}>
              <Link href="/browse" className="btn btn-primary">
                Browse Materials &rarr;
              </Link>
            </div>
          </div>

          <div className="nova-hero-visual">
            <svg className="nova-hero-svg" viewBox="0 0 420 260" fill="none" aria-hidden="true">
              <polygon points="210,36 382,122 210,208 38,122" fill="#e5e8d8" stroke="#d1d6c1" strokeWidth="2" />
              <polygon points="38,122 210,208 210,228 38,142" fill="#cbd2bd" />
              <polygon points="382,122 210,208 210,228 382,142" fill="#b4bda4" />
              <polygon points="102,94 316,196 296,206 82,104" fill="#ffffff" opacity="0.85" />
              <g transform="translate(208,68)">
                <polygon points="56,0 112,28 56,56 0,28" fill="#ffffff" />
                <polygon points="0,28 56,56 56,92 0,64" fill="#efece3" />
                <polygon points="112,28 56,56 56,92 112,64" fill="#d9d5c8" />
                <polygon points="18,14 56,34 94,14 56,-6" fill="#d8ec4b" opacity="0.7" />
              </g>
              <g transform="translate(108,88)">
                <polygon points="32,0 64,16 32,32 0,16" fill="#d8ec4b" />
                <polygon points="0,16 32,32 32,54 0,38" fill="#252e1a" />
                <polygon points="64,16 32,32 32,54 64,38" fill="#3b4829" />
              </g>
              <g transform="translate(152,144)">
                <polygon points="36,0 72,18 36,36 0,18" fill="#fbf3e2" stroke="#ecd9ad" />
                <line x1="16" y1="15" x2="48" y2="30" stroke="#252e1a" strokeWidth="3.5" strokeLinecap="round" />
                <line x1="26" y1="10" x2="58" y2="25" stroke="#488b49" strokeWidth="3.5" strokeLinecap="round" />
              </g>
              <circle cx="140" cy="84" r="6" fill="#d8ec4b" stroke="#252e1a" strokeWidth="2.5" />
              <circle cx="264" cy="96" r="6" fill="#252e1a" stroke="#ffffff" strokeWidth="2.5" />
            </svg>
            <div className="nova-hero-float">
              <span className="pill-dot" style={{ display: "inline-block", marginRight: "6px" }} />
              {stats.avg_savings}% avg. savings vs new
            </div>
          </div>
        </section>

        <section className="kpi-grid" aria-label="Key marketplace metrics">
          <article className="card card--lime kpi-card">
            <div className="kpi-card-top">
              <span>Listings Nearby</span>
            </div>
            <div className="big-metric">{stats.nearby}</div>
            <div>
              <span className="delta-pill delta-pill--lime">&uarr; {stats.radius_pct}% within {stats.radius} km</span>
            </div>
          </article>

          <article className="card kpi-card">
            <div className="kpi-card-top">
              <span>Avg. Savings</span>
            </div>
            <div className="big-metric">{stats.avg_savings}%</div>
            <div>
              <span className="delta-pill delta-pill--green">&darr; vs retail baseline</span>
            </div>
          </article>

          <article className="card kpi-card">
            <div className="kpi-card-top">
              <span>Active Sellers</span>
            </div>
            <div className="big-metric">{stats.sellers}</div>
            <div>
              <span className="delta-pill delta-pill--ochre">Top: {stats.top_category}</span>
            </div>
          </article>

          <article className="card kpi-card">
            <div className="kpi-card-top">
              <span>Avg. Transport</span>
            </div>
            <div className="big-metric">
              {currency}
              {stats.avg_transport_cost}
            </div>
            <div>
              <span className="delta-pill delta-pill--green">~{stats.avg_km} km auto fare</span>
            </div>
          </article>
        </section>

        <section className="analytics-split">
          <article className="card card--forest">
            <div className="card-head">
              <div>
                <h2 className="card-title">Transport &amp; Savings Overview</h2>
                <p className="label-muted" style={{ margin: "0.25rem 0 0" }}>
                  Estimated local pickup cost by vehicle within {stats.radius} km
                </p>
              </div>
              <span className="pill" style={{ background: "rgba(255,255,255,0.1)", borderColor: "rgba(255,255,255,0.18)", color: "#fff" }}>
                {stats.avg_savings}% avg off
              </span>
            </div>

            <svg className="sparkline-svg" viewBox="0 0 420 130" fill="none" aria-hidden="true">
              <line x1="12" y1="25" x2="408" y2="25" stroke="rgba(255,255,255,0.08)" />
              <line x1="12" y1="60" x2="408" y2="60" stroke="rgba(255,255,255,0.08)" />
              <line x1="12" y1="95" x2="408" y2="95" stroke="rgba(255,255,255,0.08)" />
              <path d="M18 98 L95 82 L175 68 L252 50 L330 34 L398 18 L398 118 L18 118 Z" fill="rgba(216, 236, 75, 0.14)" />
              <path d="M18 98 L95 82 L175 68 L252 50 L330 34 L398 18" stroke="#d8ec4b" strokeWidth="3" strokeLinecap="round" />
              <circle cx="398" cy="18" r="5" fill="#ffffff" stroke="#d8ec4b" strokeWidth="3" />
            </svg>

            <div className="forest-sub-grid">
              {vehicles.map((v) => (
                <div key={v.slug} className="forest-mini-box">
                  <div className="label-muted" style={{ fontSize: "11px" }}>
                    {v.label}
                  </div>
                  <div style={{ fontSize: "16px", fontWeight: 600, color: "#d8ec4b" }}>
                    {currency}
                    {v.cost}
                  </div>
                </div>
              ))}
            </div>
          </article>

          <article className="card">
            <div className="card-head">
              <h2 className="card-title">Category Mix</h2>
              <Link href="/browse" className="label-muted" style={{ fontWeight: 500 }}>
                Filter &rarr;
              </Link>
            </div>

            <div className="donut-wrap">
              <svg className="donut-svg" viewBox="0 0 40 40" aria-label="Category mix donut chart">
                <circle cx="20" cy="20" r="16" fill="none" stroke="#efece3" strokeWidth="5.5" />
                {categories.map((cat) =>
                  cat.dash_len > 0 ? (
                    <circle
                      key={cat.slug}
                      cx="20"
                      cy="20"
                      r="16"
                      fill="none"
                      stroke={cat.color}
                      strokeWidth="5.5"
                      strokeDasharray={`${cat.dash_len} ${cat.dash_gap}`}
                      strokeDashoffset={cat.dash_offset}
                    />
                  ) : null
                )}
              </svg>

              <div className="legend-list">
                {categories.slice(0, 4).map((cat) => (
                  <div key={cat.slug} className="legend-row">
                    <span className="legend-left">
                      <span className={`legend-swatch tone-${cat.slug}`} />
                      {cat.label.slice(0, 14)}
                    </span>
                    <strong>{cat.pct}%</strong>
                  </div>
                ))}
              </div>
            </div>

            <div className="card-foot">
              <span>
                Total active listings: <strong>{stats.listings}</strong> across 6 categories
              </span>
            </div>
          </article>
        </section>

        <section className="card">
          <div className="card-head">
            <h2 className="card-title">Nearby Surplus</h2>
            <Link href="/browse" className="label-muted" style={{ fontWeight: 500, color: "var(--text)" }}>
              View All Materials &rarr;
            </Link>
          </div>

          {featured.length > 0 ? (
            <div className="top-materials-grid">
              {featured.slice(0, 3).map((item) => (
                <Link key={item.id} href={`/materials/${item.id}`} className="top-material-card">
                  <div className="media-4-3">
                    {item.display_image_url ? (
                      <img src={item.display_image_url} alt={item.name} loading="lazy" />
                    ) : (
                      <CategoryPlaceholder category={item.category} />
                    )}
                    <span className={`cond-chip cond-chip--${item.condition.toLowerCase()} badge-top-left`}>
                      {item.condition}
                    </span>
                    {item.distance_km !== null && (
                      <span className="pill badge-bottom-left" style={{ padding: "0.24rem 0.6rem" }}>
                        <span className="pill-dot" aria-hidden="true" />
                        {item.distance_km} km
                      </span>
                    )}
                  </div>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: "15.5px" }}>{item.name}</div>
                    <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: "0.5rem", marginTop: "0.2rem" }}>
                      <span style={{ fontWeight: 700, fontSize: "16px" }}>
                        {currency}
                        {Math.round(item.selling_price).toLocaleString("en-IN")}
                      </span>
                      <span className="label-muted">
                        {item.quantity} {item.unit} &bull; {item.savings_percent}% off
                      </span>
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          ) : (
            <div className="inner-block" style={{ textAlign: "center" }}>
              <p className="label-muted" style={{ margin: 0 }}>
                No surplus listings available yet. Use <strong>Sell Materials</strong> in the left panel to post one.
              </p>
            </div>
          )}
        </section>

        <section className="category-strip" aria-label="Browse by category">
          {categories.map((cat) => (
            <Link key={cat.slug} href={`/browse?category=${cat.slug}`} className="cat-tile-link">
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div className="cat-icon-box">
                  <CategoryIcon category={cat.slug} />
                </div>
                <span className="pill pill--soft" style={{ padding: "0.2rem 0.55rem" }}>
                  {cat.count}
                </span>
              </div>
              <div style={{ fontWeight: 600, fontSize: "13.5px" }}>{cat.label}</div>
              <div className="label-muted" style={{ fontSize: "11.5px" }}>
                {cat.subtitle.slice(0, 26)}
              </div>
            </Link>
          ))}
        </section>

        <section className="card">
          <div className="card-head">
            <h2 className="card-title">Recent Listings</h2>
            <Link href="/browse" className="label-muted" style={{ fontWeight: 500, color: "var(--text)" }}>
              Browse All &rarr;
            </Link>
          </div>

          <div className="nova-table-wrap">
            <table className="nova-table">
              <thead>
                <tr>
                  <th>Material</th>
                  <th>Seller</th>
                  <th>Distance</th>
                  <th>Amount</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {featured.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.7rem" }}>
                        <div className="table-thumb">
                          {item.display_image_url ? (
                            <img src={item.display_image_url} alt={item.name} loading="lazy" />
                          ) : (
                            <CategoryPlaceholder category={item.category} compact showLabel={false} />
                          )}
                        </div>
                        <div>
                          <div style={{ fontWeight: 600 }}>{item.name}</div>
                          <div className="label-muted" style={{ fontSize: "11.5px" }}>
                            {item.quantity} {item.unit} &bull; {item.category_display}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td>{item.seller?.name}</td>
                    <td>{item.distance_km !== null ? `${item.distance_km} km` : "-"}</td>
                    <td>
                      <strong>
                        {currency}
                        {Math.round(item.selling_price).toLocaleString("en-IN")}
                      </strong>
                    </td>
                    <td>
                      <span className="status-pill status-pill--available">{item.status_display}</span>
                    </td>
                    <td>
                      <Link href={`/materials/${item.id}`} className="btn btn-secondary btn-sm">
                        Inspect
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card" id="how-it-works">
          <p className="eyebrow">WORKFLOW</p>
          <h2 className="card-title">How BuildBack Works</h2>
          <div className="steps-track">
            {[
              ["01", "Post", "Add leftover quantity, real photos, and site pin."],
              ["02", "Discover", "Filter surplus strictly within a 20 km radius."],
              ["03", "Calculate", "Check bike, auto, or mini-truck fare vs retail."],
              ["04", "Contact", "Call or WhatsApp the seller directly."],
              ["05", "Collect", "Inspect on site and pick up locally."],
            ].map(([num, stepTitle, desc]) => (
              <div key={num} className="step-node">
                <div className="step-circle">{num}</div>
                <div>
                  <h3 className="step-title">{stepTitle}</h3>
                  <p className="step-desc">{desc}</p>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
