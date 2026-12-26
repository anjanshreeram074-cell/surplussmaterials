"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import CategoryPlaceholder from "@/components/CategoryPlaceholder";
import MapWidget, { requestBrowserGps } from "@/components/MapWidget";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";

export default function MaterialDetailPage({ params }) {
  const { id } = use(params);
  const router = useRouter();
  const { user, loading: authLoading, config, refresh } = useAuth();

  const [material, setMaterial] = useState(null);
  const [buyerLocation, setBuyerLocation] = useState(null);
  const [vehicleDefaults, setVehicleDefaults] = useState({});
  const [isOwner, setIsOwner] = useState(false);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");

  const [activeImageUrl, setActiveImageUrl] = useState("");

  // Calculator state
  const [qtyNeeded, setQtyNeeded] = useState("");
  const [vehicle, setVehicle] = useState("auto");
  const [perKmRate, setPerKmRate] = useState("20");
  const [minFare, setMinFare] = useState("150");
  const [newUnitPrice, setNewUnitPrice] = useState("");
  const [buyerLat, setBuyerLat] = useState("");
  const [buyerLng, setBuyerLng] = useState("");

  const [calcState, setCalcState] = useState("empty"); // empty | loading | error | result
  const [calcError, setCalcError] = useState("");
  const [calcResult, setCalcResult] = useState(null);
  const [distanceDisplay, setDistanceDisplay] = useState("");

  // Anti-misuse report state
  const [alreadyReported, setAlreadyReported] = useState(false);
  const [reportReasons, setReportReasons] = useState([]);
  const [showReportForm, setShowReportForm] = useState(false);
  const [reportReason, setReportReason] = useState("unauthorized_site");
  const [reportDetails, setReportDetails] = useState("");
  const [reportBusy, setReportBusy] = useState(false);
  const [reportNotice, setReportNotice] = useState("");
  const [reportError, setReportError] = useState("");

  // Purchase quantity state
  const [purchases, setPurchases] = useState([]);
  const [buyQty, setBuyQty] = useState("");
  const [buyNote, setBuyNote] = useState("");
  const [buyBusy, setBuyBusy] = useState(false);
  const [buySuccess, setBuySuccess] = useState("");
  const [buyError, setBuyError] = useState("");

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace(`/login?next=/materials/${id}`);
    }
  }, [authLoading, user, router, id]);

  useEffect(() => {
    if (!user) return;
    let active = true;
    apiFetch(`/api/materials/${id}/`).then((res) => {
      if (!active) return;
      setLoading(false);
      if (res.status === 401) {
        router.replace(`/login?next=/materials/${id}`);
        return;
      }
      if (!res.ok || !res.data?.ok) {
        setErrorMsg(res.data?.error || "Material listing not found.");
        return;
      }

      const mat = res.data.material;
      setMaterial(mat);
      setIsOwner(Boolean(res.data.is_owner));
      setAlreadyReported(Boolean(res.data.already_reported));
      setReportReasons(res.data.report_reasons || []);
      setPurchases(res.data.purchases || []);
      setBuyerLocation(res.data.buyer_location || null);
      setVehicleDefaults(res.data.vehicle_defaults || {});
      setActiveImageUrl(mat.display_image_url || (mat.images?.[0]?.url ?? ""));
      setQtyNeeded(String(mat.quantity));
      setBuyQty(String(mat.quantity));

      const defaults = res.data.vehicle_defaults || {};
      if (defaults.auto) {
        setPerKmRate(String(defaults.auto.per_km_rate));
        setMinFare(String(defaults.auto.min_fare));
      }
      if (res.data.buyer_location) {
        setBuyerLat(String(res.data.buyer_location.lat));
        setBuyerLng(String(res.data.buyer_location.lng));
      }
      if (mat.distance_km !== null && mat.distance_km !== undefined) {
        const mins = mat.duration_minutes ? ` (~${mat.duration_minutes} min)` : "";
        setDistanceDisplay(`${mat.distance_km} km${mins}`);
      }
    });
    return () => {
      active = false;
    };
  }, [user, id, router]);

  const handleVehicleChange = (nextVehicle) => {
    setVehicle(nextVehicle);
    const info = vehicleDefaults[nextVehicle];
    if (info) {
      setPerKmRate(String(info.per_km_rate));
      setMinFare(String(info.min_fare));
    }
  };

  const handleUpdateGps = async () => {
    try {
      const coords = await requestBrowserGps();
      const latStr = coords.lat.toFixed(6);
      const lngStr = coords.lng.toFixed(6);
      setBuyerLat(latStr);
      setBuyerLng(lngStr);
      setBuyerLocation({
        lat: coords.lat,
        lng: coords.lng,
        address: "Current GPS location",
        is_default: false,
      });
      const res = await apiFetch(
        `/api/materials/${id}/?lat=${encodeURIComponent(latStr)}&lng=${encodeURIComponent(lngStr)}`
      );
      if (res.ok && res.data?.material) {
        const mat = res.data.material;
        setMaterial(mat);
        if (mat.distance_km !== null && mat.distance_km !== undefined) {
          const mins = mat.duration_minutes ? ` (~${mat.duration_minutes} min)` : "";
          setDistanceDisplay(`${mat.distance_km} km${mins}`);
        }
      }
    } catch (err) {
      setCalcError(err.message || "Unable to access GPS.");
      setCalcState("error");
    }
  };

  const runCalculator = async (e) => {
    if (e) e.preventDefault();
    if (!material) return;
    setCalcError("");

    const qNum = Number(qtyNeeded);
    const rateNum = Number(perKmRate);
    const fareNum = Number(minFare);

    if (!Number.isFinite(qNum) || qNum <= 0 || qNum > Number(material.quantity)) {
      setCalcError(`Quantity needed must be between 0.01 and ${material.quantity} ${material.unit}.`);
      setCalcState("error");
      return;
    }
    if (!Number.isFinite(rateNum) || rateNum < 0 || !Number.isFinite(fareNum) || fareNum < 0) {
      setCalcError("Per-km rate and minimum fare must be zero or positive.");
      setCalcState("error");
      return;
    }

    setCalcState("loading");
    const payload = {
      material_id: material.id,
      quantity_needed: qNum,
      vehicle,
      per_km_rate: rateNum,
      min_fare: fareNum,
      buyer_lat: buyerLat ? Number(buyerLat) : undefined,
      buyer_lng: buyerLng ? Number(buyerLng) : undefined,
    };
    if (newUnitPrice.trim() !== "") {
      payload.new_price_per_unit = Number(newUnitPrice);
    }

    const res = await apiFetch("/api/calculator/estimate/", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    if (!res.ok || !res.data?.ok) {
      setCalcError(res.data?.error || "Unable to compute savings estimate right now.");
      setCalcState("error");
      return;
    }

    setCalcResult(res.data.estimate);
    setDistanceDisplay(
      `${res.data.estimate.road_distance_km} km (~${res.data.duration_minutes} min)`
    );
    setCalcState("result");
  };

  const handleReportSubmit = async (e) => {
    e.preventDefault();
    if (!material) return;
    setReportBusy(true);
    setReportError("");
    setReportNotice("");
    const res = await apiFetch(`/api/materials/${material.id}/report/`, {
      method: "POST",
      body: JSON.stringify({
        reason: reportReason,
        details: reportDetails,
      }),
    });
    setReportBusy(false);
    if (!res.ok || !res.data?.ok) {
      setReportError(res.data?.error || "Could not submit report.");
      return;
    }
    setAlreadyReported(true);
    setShowReportForm(false);
    setReportNotice(res.data.message || "Report submitted.");
    if (res.data.quarantined) {
      setMaterial((prev) =>
        prev
          ? {
              ...prev,
              status: "under_review",
              status_display: "Under Review",
              is_under_review: true,
              seller: { ...prev.seller, phone: "", whatsapp_digits: "" },
            }
          : prev
      );
    }
  };

  const handleBuyQuantity = async (e) => {
    e.preventDefault();
    if (!material) return;
    setBuyError("");
    setBuySuccess("");

    const qtyNum = Number(buyQty);
    if (!Number.isFinite(qtyNum) || qtyNum <= 0 || qtyNum > Number(material.quantity)) {
      setBuyError(`Enter a quantity between 0.01 and ${material.quantity} ${material.unit}.`);
      return;
    }

    setBuyBusy(true);
    const res = await apiFetch(`/api/materials/${material.id}/buy/`, {
      method: "POST",
      body: JSON.stringify({
        quantity_bought: qtyNum,
        note: buyNote.trim(),
      }),
    });
    setBuyBusy(false);

    if (!res.ok || !res.data?.ok) {
      setBuyError(res.data?.error || "Could not record purchase quantity.");
      return;
    }

    const updatedMat = res.data.material;
    setMaterial((prev) => (prev ? { ...prev, ...updatedMat } : updatedMat));
    if (res.data.purchase) {
      setPurchases((prev) => [res.data.purchase, ...prev]);
    }
    setBuyQty(String(updatedMat.remaining_quantity || updatedMat.quantity || ""));
    setQtyNeeded(String(updatedMat.remaining_quantity || updatedMat.quantity || ""));
    setBuyNote("");
    setBuySuccess(res.data.message || "Purchase recorded and seller updated.");
    await refresh();
  };

  if (authLoading || !user) {
    return (
      <AppShell title="Material details" greeting="Inspect listing">
        <div className="state-box">Checking authentication...</div>
      </AppShell>
    );
  }

  if (loading) {
    return (
      <AppShell title="Loading material..." greeting="Inspect listing">
        <div className="state-box">Loading listing specifications...</div>
      </AppShell>
    );
  }

  if (errorMsg || !material) {
    return (
      <AppShell title="Listing unavailable" greeting="Inspect listing">
        <div className="state-box">
          <p>{errorMsg || "Material not found."}</p>
          <Link href="/browse" className="btn btn-primary btn-sm">
            Back to Browse
          </Link>
        </div>
      </AppShell>
    );
  }

  const currency = config?.currency_symbol || "₹";
  const images = material.images || [];
  const mainImg = activeImageUrl || material.display_image_url;
  const sellerName = material.seller?.name || "Seller";
  const sellerPhone = material.seller?.phone || "";
  const sellerWhatsapp = material.seller?.whatsapp_digits || "";
  const whatsappText = encodeURIComponent(
    `Hi ${sellerName}, I am interested in ${material.name} on BuildBack.`
  );
  const createdDisplay = material.created_at
    ? new Date(material.created_at).toLocaleDateString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : "-";

  return (
    <AppShell
      title={material.name}
      greeting={material.category_display}
      badge={material.status_display}
      buyerLocation={buyerLocation}
    >
      <div style={{ marginBottom: "1rem", display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
        <Link href="/browse" className="btn btn-secondary btn-sm">
          &larr; Back to Browse
        </Link>
        {isOwner ? (
          <Link href={`/materials/${material.id}/edit`} className="btn btn-primary btn-sm">
            Edit Listing
          </Link>
        ) : null}
      </div>

      {material.is_under_review ? (
        <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
          This listing is currently suspended under review following a site-ownership or photo verification report.
          Direct contact is paused until verified.
        </div>
      ) : null}

      <div className="detail-layout">
        <div className="detail-col">
          <section className="card">
            <div className="media-4-3">
              {mainImg ? (
                <img src={mainImg} alt={material.name} />
              ) : (
                <CategoryPlaceholder category={material.category} />
              )}
            </div>

            {images.length > 1 ? (
              <div className="gallery-thumbs" role="list" aria-label="Material photos">
                {images.map((img, idx) => (
                  <button
                    key={img.id || idx}
                    type="button"
                    className={`gallery-thumb-btn ${mainImg === img.url ? "is-active" : ""}`}
                    onClick={() => setActiveImageUrl(img.url)}
                    aria-label={`View photo ${idx + 1}`}
                  >
                    <img src={img.url} alt={`${material.name} photo ${idx + 1}`} />
                  </button>
                ))}
              </div>
            ) : null}
          </section>

          <section className="card">
            <div className="card-head">
              <div>
                <p className="eyebrow">{material.category_display}</p>
                <h2 className="card-title">Material specifications</h2>
              </div>
              <span
                className={`status-pill ${
                  material.status === "available" ? "status-pill--available" : "status-pill--sold"
                }`}
              >
                {material.status_display}
              </span>
            </div>

            <div className="specs-grid">
              <div className="spec-box">
                <span className="spec-label">Quantity Available</span>
                <span className="spec-value">
                  {material.status === "sold"
                    ? `0 / ${material.initial_quantity || material.quantity} ${material.unit} (Sold out)`
                    : material.sold_quantity > 0
                    ? `${material.remaining_quantity} / ${material.initial_quantity} ${material.unit} (${material.sold_quantity} bought)`
                    : `${material.quantity} ${material.unit}`}
                </span>
              </div>
              <div className="spec-box">
                <span className="spec-label">Unit Price</span>
                <span className="spec-value">
                  {currency}
                  {material.unit_selling_price} / {material.unit}
                </span>
              </div>
              <div className="spec-box">
                <span className="spec-label">Condition</span>
                <span className="spec-value">{material.condition}</span>
              </div>
              <div className="spec-box">
                <span className="spec-label">Road Distance</span>
                <span className="spec-value">{distanceDisplay || "Location pending"}</span>
              </div>
              <div className="spec-box">
                <span className="spec-label">Seller</span>
                <span className="spec-value">{sellerName}</span>
              </div>
              <div className="spec-box">
                <span className="spec-label">Ownership &amp; Context</span>
                <span className="spec-value">
                  {material.location_context_display || "Construction Site"} &bull;{" "}
                  {material.uploader_role_display || "Site / Property Owner"}
                  {material.site_pin_verified ? " • Site-PIN Verified" : ""}
                  {material.owner_verified ? " • Owner Verified" : ""}
                </span>
              </div>
              {material.site_name ? (
                <div className="spec-box">
                  <span className="spec-label">Construction Site</span>
                  <span className="spec-value">{material.site_name}</span>
                </div>
              ) : null}
              <div className="spec-box">
                <span className="spec-label">Posted On</span>
                <span className="spec-value">{createdDisplay}</span>
              </div>
            </div>

            {material.location?.address ? (
              <div className="inner-block" style={{ marginTop: "0.9rem" }}>
                <span className="spec-label">Pickup Area</span>
                <span className="spec-value">{material.location.address}</span>
              </div>
            ) : null}
          </section>

          {material.location ? (
            <section className="card">
              <div className="card-head">
                <div>
                  <p className="eyebrow">PICKUP SITE</p>
                  <h2 className="card-title">Pickup location map</h2>
                </div>
                <button type="button" className="btn btn-secondary btn-sm" onClick={handleUpdateGps}>
                  Update My GPS
                </button>
              </div>

              <div className="map-shell">
                <MapWidget
                  apiKey={config?.google_maps_api_key || ""}
                  lat={material.location.lat}
                  lng={material.location.lng}
                  pins={[
                    {
                      id: material.id,
                      title: material.name,
                      price: Math.round(material.selling_price),
                      lat: material.location.lat,
                      lng: material.location.lng,
                      url: `/materials/${material.id}`,
                    },
                  ]}
                  currency={currency}
                />
              </div>
              {material.location.is_approximate ? (
                <p className="field-hint" style={{ margin: "0.65rem 0 0" }}>
                  Approximate ~150m site zone is shown to protect construction site security. Call or WhatsApp the
                  authorized seller for exact gate pickup details.
                </p>
              ) : null}
            </section>
          ) : null}
        </div>

        <aside className="detail-col">
          <section className="card card--cream">
            <p className="eyebrow">LISTING PRICE</p>
            <div className="kpi-number-row" style={{ marginBottom: "0.4rem" }}>
              <div className="big-metric">
                {currency}
                {Math.round(material.selling_price)}
              </div>
              <span className="delta-pill delta-pill--green">{material.savings_percent}% off retail</span>
            </div>
            <p className="label-muted" style={{ margin: 0 }}>
              Retail baseline:{" "}
              <span style={{ textDecoration: "line-through" }}>
                {currency}
                {Math.round(material.original_price)}
              </span>{" "}
              &bull; {currency}
              {material.unit_original_price}/{material.unit}
            </p>
          </section>

          {!isOwner && material.status === "available" ? (
            <section className="card" aria-labelledby="buy-qty-heading">
              <p className="eyebrow">PURCHASE QUANTITY</p>
              <h2 className="card-title" id="buy-qty-heading" style={{ marginBottom: "0.35rem" }}>
                Buy leftover material
              </h2>
              <p className="label-muted" style={{ margin: "0 0 0.85rem" }}>
                Available: <strong>{material.quantity}</strong> of{" "}
                <strong>{material.initial_quantity || material.quantity} {material.unit}</strong>. Recording your
                quantity automatically deducts stock and notifies the seller.
              </p>

              <form className="form-grid" onSubmit={handleBuyQuantity} noValidate>
                <div className="form-row-2">
                  <div>
                    <label htmlFor="buy-qty-input">Quantity Bought ({material.unit})</label>
                    <input
                      id="buy-qty-input"
                      type="number"
                      step="0.01"
                      min="0.01"
                      max={material.quantity}
                      value={buyQty}
                      onChange={(e) => setBuyQty(e.target.value)}
                      required
                    />
                  </div>
                  <div>
                    <label htmlFor="buy-note-input">Pickup Note (optional)</label>
                    <input
                      id="buy-note-input"
                      type="text"
                      value={buyNote}
                      onChange={(e) => setBuyNote(e.target.value)}
                      placeholder="e.g. Pickup today 4 PM"
                    />
                  </div>
                </div>

                {Number(buyQty) > 0 && Number(buyQty) <= Number(material.quantity) ? (
                  <div className="inner-block" style={{ fontSize: "13px" }}>
                    Estimated total:{" "}
                    <strong>
                      {currency}
                      {(Number(buyQty) * Number(material.unit_selling_price || 0)).toFixed(2)}
                    </strong>{" "}
                    &bull; Remaining for seller:{" "}
                    <strong>
                      {Math.max(0, Number(material.quantity) - Number(buyQty)).toFixed(2).replace(/\.00$/, "")}{" "}
                      {material.unit}
                    </strong>
                  </div>
                ) : null}

                {buyError ? <p className="field-error">{buyError}</p> : null}
                {buySuccess ? (
                  <p style={{ margin: 0, fontSize: "13px", fontWeight: 600, color: "var(--green)" }}>
                    {buySuccess}
                  </p>
                ) : null}

                <button type="submit" className="btn btn-primary btn-block" disabled={buyBusy}>
                  {buyBusy ? "Updating stock..." : "Confirm Bought Quantity"}
                </button>
              </form>
            </section>
          ) : null}

          {purchases.length > 0 ? (
            <section className="card">
              <p className="eyebrow">{isOwner ? "SELLER STOCK UPDATES" : "YOUR PURCHASES"}</p>
              <h2 className="card-title" style={{ marginBottom: "0.75rem" }}>
                {isOwner ? "Quantity bought by buyers" : "Your recorded quantity"}
              </h2>
              <div style={{ display: "grid", gap: "0.55rem" }}>
                {purchases.map((p) => (
                  <div key={p.id} className="inner-block" style={{ fontSize: "13px" }}>
                    <div style={{ fontWeight: 600 }}>
                      {p.buyer_name} bought {p.quantity_bought} / {p.initial_quantity} {p.unit} ({currency}
                      {p.total_amount})
                    </div>
                    <div className="label-muted" style={{ fontSize: "12px", marginTop: "0.15rem" }}>
                      Remaining after purchase: {p.remaining_after} {p.unit}
                      {p.buyer_phone ? ` • Phone: ${p.buyer_phone}` : ""}
                      {p.note ? ` • Note: ${p.note}` : ""}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          <section className="card">
            <p className="eyebrow">DIRECT SELLER CONTACT</p>
            <h2 className="card-title" style={{ marginBottom: "0.35rem" }}>
              {sellerName}
            </h2>
            {material.is_under_review ? (
              <p className="label-muted" style={{ margin: 0 }}>
                Contact is paused while this listing undergoes site-ownership verification.
              </p>
            ) : material.status === "sold" ? (
              <p className="label-muted" style={{ margin: 0 }}>
                This listing has been marked as sold. Contact links are closed.
              </p>
            ) : (
              <>
                <p className="label-muted" style={{ margin: "0 0 1rem" }}>
                  Inspect the material on site and verify seller authorization before confirming pickup.
                </p>
                <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
                  {sellerPhone ? (
                    <a href={`tel:${sellerPhone.replace(/\s+/g, "")}`} className="btn btn-primary btn-sm">
                      Call {sellerPhone}
                    </a>
                  ) : null}
                  {sellerWhatsapp ? (
                    <a
                      href={`https://wa.me/${sellerWhatsapp}?text=${whatsappText}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-secondary btn-sm"
                    >
                      WhatsApp Seller
                    </a>
                  ) : null}
                </div>
              </>
            )}

            {!isOwner ? (
              <div style={{ marginTop: "1rem", paddingTop: "0.9rem", borderTop: "1px solid var(--line)" }}>
                {reportNotice ? (
                  <p style={{ margin: 0, fontSize: "13px", fontWeight: 600, color: "var(--green)" }}>{reportNotice}</p>
                ) : alreadyReported ? (
                  <p className="label-muted" style={{ margin: 0, fontSize: "12px" }}>
                    You reported this listing for review.
                  </p>
                ) : !showReportForm ? (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setShowReportForm(true)}
                  >
                    Report Unauthorized Site Upload / Stolen Photos
                  </button>
                ) : (
                  <form className="form-grid" onSubmit={handleReportSubmit}>
                    <label htmlFor="report-reason">Report Reason</label>
                    <select
                      id="report-reason"
                      value={reportReason}
                      onChange={(e) => setReportReason(e.target.value)}
                    >
                      {(reportReasons.length
                        ? reportReasons
                        : [
                            { value: "unauthorized_site", label: "Unauthorized upload from my construction site" },
                            { value: "stolen_photos", label: "Stolen or reused site photos" },
                            { value: "misleading_details", label: "Misleading quantity, price, or material details" },
                            { value: "suspected_fraud", label: "Suspected fraud or impersonation" },
                          ]
                      ).map((r) => (
                        <option key={r.value} value={r.value}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                    <label htmlFor="report-details">Details (optional)</label>
                    <textarea
                      id="report-details"
                      rows={2}
                      value={reportDetails}
                      onChange={(e) => setReportDetails(e.target.value)}
                      placeholder="Describe the construction site or photo ownership issue..."
                    />
                    {reportError ? <p className="field-error">{reportError}</p> : null}
                    <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                      <button type="submit" className="btn btn-danger btn-sm" disabled={reportBusy}>
                        {reportBusy ? "Submitting..." : "Submit Report"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => setShowReportForm(false)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                )}
              </div>
            ) : null}
          </section>

          <section className="card" aria-labelledby="calc-heading">
            <div className="card-head">
              <div>
                <p className="eyebrow">MODULE 2 &bull; SAVINGS CHECK</p>
                <div className="card-title-row">
                  <h2 className="card-title" id="calc-heading">
                    Transport &amp; savings calculator
                  </h2>
                  <span className="info-dot" title="transport = max(min fare, road km x per-km rate)">
                    i
                  </span>
                </div>
              </div>
            </div>

            <form className="form-grid" onSubmit={runCalculator} noValidate>
              <div className="form-row-2">
                <div>
                  <label htmlFor="calc-qty">Quantity Needed ({material.unit})</label>
                  <input
                    id="calc-qty"
                    type="number"
                    step="0.01"
                    min="0.01"
                    max={material.quantity}
                    value={qtyNeeded}
                    onChange={(e) => setQtyNeeded(e.target.value)}
                  />
                </div>

                <div>
                  <label htmlFor="calc-vehicle">Vehicle</label>
                  <select
                    id="calc-vehicle"
                    value={vehicle}
                    onChange={(e) => handleVehicleChange(e.target.value)}
                  >
                    {Object.entries(vehicleDefaults).map(([slug, info]) => (
                      <option key={slug} value={slug}>
                        {info.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="form-row-2">
                <div>
                  <label htmlFor="calc-rate">Per-km Rate ({currency})</label>
                  <input
                    id="calc-rate"
                    type="number"
                    step="0.5"
                    min="0"
                    value={perKmRate}
                    onChange={(e) => setPerKmRate(e.target.value)}
                  />
                </div>

                <div>
                  <label htmlFor="calc-min-fare">Min Fare ({currency})</label>
                  <input
                    id="calc-min-fare"
                    type="number"
                    step="1"
                    min="0"
                    value={minFare}
                    onChange={(e) => setMinFare(e.target.value)}
                  />
                </div>
              </div>

              <div>
                <label htmlFor="calc-new-unit">New Retail Price / {material.unit} (optional)</label>
                <input
                  id="calc-new-unit"
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={newUnitPrice}
                  onChange={(e) => setNewUnitPrice(e.target.value)}
                  placeholder={`Default: ${currency}${material.unit_original_price}`}
                />
              </div>

              {material.status === "sold" ? (
                <>
                  <div className="alert-inline" role="status">
                    This listing has been marked as sold. Calculator estimates are disabled.
                  </div>
                  <button type="submit" className="btn btn-primary btn-block" disabled>
                    Listing Sold
                  </button>
                </>
              ) : (
                <button
                  type="submit"
                  className="btn btn-primary btn-block"
                  disabled={calcState === "loading"}
                >
                  {calcState === "loading" ? "Calculating..." : "Calculate Savings"}
                </button>
              )}
            </form>

            {calcState === "empty" ? (
              <div className="inner-block" style={{ marginTop: "1rem", textAlign: "center" }}>
                <p className="label-muted" style={{ margin: 0 }}>
                  Enter quantity and vehicle above to calculate total cost and verdict.
                </p>
              </div>
            ) : null}

            {calcState === "loading" ? (
              <div className="inner-block" style={{ marginTop: "1rem", textAlign: "center" }}>
                <p className="label-muted" style={{ margin: 0 }}>
                  Calculating road distance &amp; savings...
                </p>
              </div>
            ) : null}

            {calcState === "error" ? (
              <div className="alert-inline" style={{ marginTop: "1rem" }}>
                <p style={{ margin: "0 0 0.6rem" }}>{calcError || "Unable to calculate right now."}</p>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => runCalculator()}>
                  Retry
                </button>
              </div>
            ) : null}

            {calcState === "result" && calcResult ? (
              <div className="calc-metrics">
                <div className="calc-row">
                  <span className="label-muted">Verdict</span>
                  <span
                    className={`verdict-pill ${
                      calcResult.is_worth_buying ? "verdict-pill--worth" : "verdict-pill--not"
                    }`}
                  >
                    {calcResult.verdict}
                  </span>
                </div>

                <div className="calc-kpi-grid">
                  <div className="spec-box">
                    <span className="spec-label">Total Landed Cost</span>
                    <span className="big-metric" style={{ fontSize: "1.6rem" }}>
                      {currency}
                      {calcResult.total_cost}
                    </span>
                  </div>
                  <div className="spec-box">
                    <span className="spec-label">Net Savings vs New</span>
                    <span className="big-metric" style={{ fontSize: "1.6rem" }}>
                      {currency}
                      {calcResult.savings_amount} ({calcResult.savings_percent}%)
                    </span>
                  </div>
                </div>

                <div className="calc-row">
                  <span className="label-muted">Road Distance</span>
                  <strong>{calcResult.road_distance_km} km</strong>
                </div>
                <div className="calc-row">
                  <span className="label-muted">Material Cost</span>
                  <span>
                    {currency}
                    {calcResult.material_cost}
                  </span>
                </div>
                <div className="calc-row">
                  <span className="label-muted">Transport Cost</span>
                  <span>
                    {currency}
                    {calcResult.transport_cost}
                  </span>
                </div>
                <div className="calc-row">
                  <span className="label-muted">Buying New Cost</span>
                  <span>
                    {currency}
                    {calcResult.new_total_cost}
                  </span>
                </div>
              </div>
            ) : null}
          </section>
        </aside>
      </div>
    </AppShell>
  );
}
