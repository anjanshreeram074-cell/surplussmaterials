"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "./AuthContext";

const PUBLIC_PATHS = new Set(["/login", "/register", "/forgot-password", "/verify-email"]);

function normalizePath(pathname) {
  if (!pathname) return "/";
  return pathname.replace(/\/+$/, "") || "/";
}

function isPublicRoute(pathname) {
  const clean = normalizePath(pathname);
  if (PUBLIC_PATHS.has(clean)) return true;
  return clean.startsWith("/reset/") || clean.startsWith("/owner-approval/");
}

export default function AppShell({
  title = "Marketplace Overview",
  greeting = "Welcome",
  badge = null,
  buyerLocation = null,
  searchInitial = "",
  children,
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, counts, config, loading, backendUnavailable, refresh } = useAuth();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  const cleanPath = normalizePath(pathname);
  const isPublic = isPublicRoute(cleanPath);

  useEffect(() => {
    if (!loading && !backendUnavailable && !user && !isPublic) {
      const target = cleanPath === "/" ? "/login/" : `/login/?next=${encodeURIComponent(pathname || "/")}`;
      router.replace(target);
    }
  }, [loading, backendUnavailable, user, isPublic, cleanPath, pathname, router]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") {
        setDrawerOpen(false);
        setMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function handleLogout() {
    await apiFetch("/api/auth/logout/", { method: "POST" });
    await refresh();
    router.replace("/login");
  }

  function handleSearchSubmit(e) {
    e.preventDefault();
    const raw = new FormData(e.currentTarget).get("q");
    const q = typeof raw === "string" ? raw.trim() : "";
    router.push(q ? `/browse?q=${encodeURIComponent(q)}` : "/browse");
  }

  if (!isPublic && (loading || backendUnavailable || !user)) {
    return (
      <div className="nova-outer">
        <div className="nova-shell nova-shell--auth">
          <div className="nova-main-wrap">
            <div className="auth-wrap">
              <div className="card" style={{ textAlign: "center", display: "grid", gap: "0.75rem" }}>
                <p className="label-muted" style={{ margin: 0 }}>
                  {backendUnavailable
                    ? "Backend server is waking up on Render (free tier cold start takes ~20–40 seconds)..."
                    : "Connecting to backend & checking session..."}
                </p>
                {backendUnavailable ? (
                  <div>
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => refresh()}>
                      Retry Connection
                    </button>
                  </div>
                ) : null}
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const locAddress = buyerLocation?.address || config.default_location?.address || "Bengaluru, Karnataka";

  return (
    <div className="nova-outer">
      <div className={`nova-shell ${!user ? "nova-shell--auth" : ""}`}>
        {user && (
          <aside className="nova-sidebar" aria-label="Sidebar navigation">
            <div>
              <Link href="/" className="sidebar-brand">
                <span className="brand-mark" aria-hidden="true">
                  B
                </span>
                <span>
                  <span className="brand-name">BuildBack</span>
                  <span className="brand-sub">Surplus Hub</span>
                </span>
              </Link>

              <nav className="sidebar-nav">
                <Link href="/" className={`sidebar-link ${cleanPath === "/" ? "is-active" : ""}`}>
                  <span className="sidebar-link-left">
                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <rect x="3" y="3" width="7" height="7" rx="1.5" />
                      <rect x="14" y="3" width="7" height="7" rx="1.5" />
                      <rect x="3" y="14" width="7" height="7" rx="1.5" />
                      <rect x="14" y="14" width="7" height="7" rx="1.5" />
                    </svg>
                    <span>Dashboard</span>
                  </span>
                </Link>

                <Link
                  href="/browse"
                  className={`sidebar-link ${cleanPath.startsWith("/browse") || (cleanPath.startsWith("/materials/") && !cleanPath.endsWith("/edit")) ? "is-active" : ""}`}
                >
                  <span className="sidebar-link-left">
                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <circle cx="11" cy="11" r="7" />
                      <line x1="20" y1="20" x2="16.2" y2="16.2" />
                    </svg>
                    <span>Browse Materials</span>
                  </span>
                  <span className="sidebar-badge">{counts.browse}</span>
                </Link>

                <Link
                  href="/sell"
                  className={`sidebar-link ${cleanPath === "/sell" || cleanPath.endsWith("/edit") ? "is-active" : ""}`}
                >
                  <span className="sidebar-link-left">
                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <path d="M12 5v14M5 12h14" />
                    </svg>
                    <span>Sell Materials</span>
                  </span>
                </Link>

                <Link href="/my-listings" className={`sidebar-link ${cleanPath === "/my-listings" ? "is-active" : ""}`}>
                  <span className="sidebar-link-left">
                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2" />
                      <rect x="9" y="3" width="6" height="4" rx="1" />
                    </svg>
                    <span>My Listings</span>
                  </span>
                  <span className="sidebar-badge">{counts.my_listings}</span>
                </Link>

                <Link href="/#how-it-works" className="sidebar-link">
                  <span className="sidebar-link-left">
                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <circle cx="12" cy="12" r="9" />
                      <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
                      <line x1="12" y1="17" x2="12.01" y2="17" />
                    </svg>
                    <span>How it Works</span>
                  </span>
                </Link>
              </nav>
            </div>

            <svg className="sidebar-botanical" width="160" height="160" viewBox="0 0 160 160" fill="none" aria-hidden="true">
              <path d="M24 150 C34 100, 65 70, 118 32" stroke="#d8ec4b" strokeWidth="4" strokeLinecap="round" />
              <ellipse cx="64" cy="84" rx="22" ry="10" transform="rotate(-30 64 84)" fill="#d8ec4b" />
              <ellipse cx="98" cy="54" rx="18" ry="8" transform="rotate(-22 98 54)" fill="#d8ec4b" />
              <ellipse cx="52" cy="116" rx="19" ry="9" transform="rotate(20 52 116)" fill="#d8ec4b" />
            </svg>

            <div className="sidebar-footer">
              <div style={{ padding: "0 0.45rem" }}>
                <div style={{ fontSize: "13px", fontWeight: 600 }}>{user.name}</div>
                <div style={{ fontSize: "11.5px", color: "rgba(244, 246, 239, 0.65)" }}>
                  {user.role_display} account
                </div>
              </div>
              <button
                type="button"
                onClick={handleLogout}
                className="btn btn-secondary btn-sm btn-block"
                style={{
                  background: "rgba(255,255,255,0.1)",
                  color: "#fff",
                  borderColor: "rgba(255,255,255,0.18)",
                }}
              >
                Sign Out
              </button>
            </div>
          </aside>
        )}

        <div className="nova-main-wrap">
          <header className="topbar">
            {user ? (
              <>
                <button
                  type="button"
                  className="icon-btn menu-toggle"
                  onClick={() => setDrawerOpen(true)}
                  aria-label="Open menu"
                  aria-expanded={drawerOpen}
                >
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                    <line x1="4" y1="7" x2="20" y2="7" />
                    <line x1="4" y1="12" x2="20" y2="12" />
                    <line x1="4" y1="17" x2="20" y2="17" />
                  </svg>
                </button>

                <form className="topbar-search-form" onSubmit={handleSearchSubmit} role="search">
                  <svg className="topbar-search-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                    <circle cx="11" cy="11" r="7" />
                    <line x1="20" y1="20" x2="16.2" y2="16.2" />
                  </svg>
                  <input
                    key={searchInitial}
                    type="text"
                    name="q"
                    defaultValue={searchInitial}
                    className="topbar-search-input"
                    placeholder="Search materials, categories, or areas..."
                    aria-label="Search surplus materials"
                  />
                </form>

                <div className="topbar-actions">
                  <div className="user-menu">
                    <button
                      type="button"
                      className="avatar-btn"
                      onClick={() => setMenuOpen((o) => !o)}
                      aria-expanded={menuOpen}
                      aria-haspopup="true"
                    >
                      <span className="avatar-circle" aria-hidden="true">
                        {(user.name || "U").slice(0, 1).toUpperCase()}
                      </span>
                      <span className="topbar-cta-desktop">{user.name}</span>
                    </button>
                    {menuOpen && (
                      <div className="user-dropdown" role="menu">
                        <div className="user-dropdown-meta">
                          <strong>{user.name}</strong>
                          <span>{user.email}</span>
                        </div>
                        <Link href="/my-listings" className="dropdown-item" onClick={() => setMenuOpen(false)}>
                          My Listings
                        </Link>
                        <button type="button" className="dropdown-item dropdown-logout" onClick={handleLogout}>
                          Sign Out
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </>
            ) : (
              <>
                <Link href="/login" className="sidebar-brand" style={{ padding: 0 }}>
                  <span className="brand-mark" aria-hidden="true">
                    B
                  </span>
                  <span>
                    <span className="brand-name" style={{ color: "var(--text)" }}>
                      BuildBack
                    </span>
                    <span className="brand-sub" style={{ color: "var(--muted)" }}>
                      Local Surplus Materials
                    </span>
                  </span>
                </Link>

                <div className="topbar-actions">
                  {cleanPath !== "/login" && (
                    <Link href="/login" className="btn btn-secondary btn-sm">
                      Sign In
                    </Link>
                  )}
                  {cleanPath !== "/register" && (
                    <Link href="/register" className="btn btn-primary btn-sm">
                      Create Account
                    </Link>
                  )}
                </div>
              </>
            )}
          </header>

          <div className="page-subheader">
            <div>
              <p className="greeting-text">
                {user ? `${greeting}, ${user.name}` : "Register or sign in to access BuildBack"}
              </p>
              <div className="title-row">
                <h1 className="page-title">{title}</h1>
                {badge}
              </div>
            </div>

            {user && (
              <div className="subheader-pills">
                <span className="pill">
                  <span className="pill-dot" aria-hidden="true" />
                  Within {config.search_radius_km} km
                </span>
                <Link href="/browse" className="pill pill--soft">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                    <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z" />
                    <circle cx="12" cy="10" r="3" />
                  </svg>
                  <span>{locAddress.slice(0, 28)}</span>
                  <span className="label-muted">&bull; Change</span>
                </Link>
              </div>
            )}
          </div>

          <main id="main-content" style={{ flex: 1 }}>
            {backendUnavailable ? (
              <div
                className="inner-block"
                role="status"
                style={{
                  marginBottom: "1rem",
                  background: "#fdf4e8",
                  border: "1px solid var(--ochre)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "0.75rem",
                  flexWrap: "wrap",
                }}
              >
                <div style={{ fontSize: "13px" }}>
                  <strong>Backend is waking up:</strong> Render&apos;s free server sleeps when idle and takes ~20–40s to start.
                </div>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => refresh()}>
                  Retry Connection
                </button>
              </div>
            ) : null}
            {user && (!user.is_email_verified || !user.is_phone_verified) && cleanPath !== "/verify-email" ? (
              <div
                className="inner-block"
                role="alert"
                style={{
                  marginBottom: "1rem",
                  background: "#fdf4e8",
                  border: "1px solid var(--ochre)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "0.75rem",
                  flexWrap: "wrap",
                }}
              >
                <div style={{ fontSize: "13px" }}>
                  <strong>Verification required:</strong>{" "}
                  {!user.is_email_verified ? `Verify your email (${user.email})` : ""}
                  {!user.is_email_verified && !user.is_phone_verified ? " and " : ""}
                  {!user.is_phone_verified ? `verify your mobile number (${user.phone})` : ""} via OTP.
                </div>
                <Link href="/verify-email" className="btn btn-primary btn-sm">
                  Verify Now
                </Link>
              </div>
            ) : null}
            {children}
          </main>

          <footer className="site-footer" id="contact">
            <div className="footer-links">
              <strong>BuildBack</strong>
              {user && (
                <>
                  <Link href="/">Dashboard</Link>
                  <Link href="/browse">Browse Materials</Link>
                  <Link href="/my-listings">My Listings</Link>
                </>
              )}
            </div>
            <div className="footer-links">
              <span>{config.contact_email}</span>
              <span>{config.contact_phone}</span>
              <span>{config.contact_address}</span>
            </div>
            <div className="footer-links">
              <span>&copy; {new Date().getFullYear()} BuildBack</span>
            </div>
          </footer>
        </div>
      </div>

      {user && drawerOpen && (
        <>
          <div className="mobile-backdrop" onClick={() => setDrawerOpen(false)} />
          <aside className="mobile-drawer is-open" aria-label="Mobile menu">
            <div className="mobile-drawer-head">
              <span className="brand-name">BuildBack</span>
              <button type="button" className="icon-btn icon-btn--sm" onClick={() => setDrawerOpen(false)} aria-label="Close menu">
                &times;
              </button>
            </div>
            <nav className="mobile-nav">
              <Link href="/" className={`mobile-link ${cleanPath === "/" ? "is-active" : ""}`} onClick={() => setDrawerOpen(false)}>
                Dashboard
              </Link>
              <Link href="/browse" className={`mobile-link ${cleanPath === "/browse" ? "is-active" : ""}`} onClick={() => setDrawerOpen(false)}>
                Browse Materials
              </Link>
              <Link href="/sell" className={`mobile-link ${cleanPath === "/sell" ? "is-active" : ""}`} onClick={() => setDrawerOpen(false)}>
                Sell Materials
              </Link>
              <Link href="/my-listings" className={`mobile-link ${cleanPath === "/my-listings" ? "is-active" : ""}`} onClick={() => setDrawerOpen(false)}>
                My Listings
              </Link>
              <button type="button" onClick={handleLogout} className="btn btn-secondary btn-block" style={{ marginTop: "0.5rem" }}>
                Sign Out
              </button>
            </nav>
          </aside>
        </>
      )}
    </div>
  );
}
