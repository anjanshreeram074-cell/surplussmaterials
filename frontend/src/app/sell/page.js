"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import CategoryPlaceholder from "@/components/CategoryPlaceholder";
import MapWidget, { requestBrowserGps } from "@/components/MapWidget";
import MaterialPhotoVerifier, { CATEGORY_INFO, checkFileCategoryMismatch } from "@/components/MaterialPhotoVerifier";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";
import { prepareImagesForUpload } from "@/lib/imagePrep";

const ALLOWED_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_FILE_BYTES = 5 * 1024 * 1024;
const MAX_IMAGES = 5;

const CATEGORIES = [
  ["tiles", "Tiles"],
  ["cement", "Cement"],
  ["bricks", "Bricks"],
  ["steel", "Steel"],
  ["pipes", "Pipes"],
  ["other", "Other"],
];

const CONDITIONS = ["Unused", "Opened", "Used"];

const UPLOADER_ROLES = [
  ["site_owner", "Site / Property Owner"],
  ["contractor", "Licensed Contractor"],
  ["site_manager", "Authorized Site Manager"],
];

export default function SellPage() {
  const router = useRouter();
  const { user, loading: authLoading, config, refresh } = useAuth();
  const fileInputRef = useRef(null);

  const [name, setName] = useState("");
  const [category, setCategory] = useState("tiles");
  const [condition, setCondition] = useState("Unused");
  const [quantity, setQuantity] = useState("");
  const [unit, setUnit] = useState("sq.ft");
  const [originalPrice, setOriginalPrice] = useState("");
  const [sellingPrice, setSellingPrice] = useState("");
  const [address, setAddress] = useState("");
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const [siteName, setSiteName] = useState("");
  const [uploaderRole, setUploaderRole] = useState("site_owner");
  const [siteAuthorizationPin, setSiteAuthorizationPin] = useState("");
  const [siteProtection, setSiteProtection] = useState(null);
  const [confirmActualPhotos, setConfirmActualPhotos] = useState(false);
  const [confirmSiteAuthorization, setConfirmSiteAuthorization] = useState(false);

  const [selectedFiles, setSelectedFiles] = useState([]);
  const [imageError, setImageError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [nonFieldErrors, setNonFieldErrors] = useState([]);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login?next=/sell");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    const defLoc = config?.default_location;
    if (defLoc && lat === "" && lng === "") {
      setLat(String(defLoc.lat ?? 12.9716));
      setLng(String(defLoc.lng ?? 77.5946));
      if (!address && defLoc.address) {
        setAddress(defLoc.address);
      }
    }
  }, [config, lat, lng, address]);

  useEffect(() => {
    if (!user) return;
    const latNum = Number(lat);
    const lngNum = Number(lng);
    if (!Number.isFinite(latNum) || !Number.isFinite(lngNum) || lat === "" || lng === "") {
      return;
    }
    let active = true;
    const timer = setTimeout(() => {
      apiFetch(`/api/sites/check/?lat=${encodeURIComponent(latNum)}&lng=${encodeURIComponent(lngNum)}`).then((res) => {
        if (active && res.ok && res.data?.ok) {
          setSiteProtection(res.data);
        }
      });
    }, 300);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [user, lat, lng]);

  const filePreviews = useMemo(() => {
    return selectedFiles.map((file) => ({
      name: file.name,
      url: URL.createObjectURL(file),
    }));
  }, [selectedFiles]);

  useEffect(() => {
    return () => {
      filePreviews.forEach((p) => URL.revokeObjectURL(p.url));
    };
  }, [filePreviews]);

  const addFiles = (incomingList) => {
    setImageError("");
    const incoming = Array.from(incomingList || []);
    const next = [...selectedFiles];

    for (const file of incoming) {
      if (!ALLOWED_TYPES.has(file.type)) {
        setImageError("Only JPG, PNG, or WebP photos are allowed.");
        return;
      }
      if (file.size > MAX_FILE_BYTES) {
        setImageError(`"${file.name}" exceeds the 5 MB limit.`);
        return;
      }
      const mismatch = checkFileCategoryMismatch(file.name, category);
      if (mismatch) {
        const expectedLabel = CATEGORY_INFO[category]?.label || category;
        setImageError(`"${file.name}" appears named for ${mismatch}, but your selected category is ${expectedLabel}. Please upload actual ${expectedLabel} photos.`);
        return;
      }
      if (next.length >= MAX_IMAGES) {
        setImageError(`You can upload at most ${MAX_IMAGES} images.`);
        break;
      }
      next.push(file);
    }
    setSelectedFiles(next);
  };

  const removeFileAt = (idx) => {
    setImageError("");
    setSelectedFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleUseGps = async () => {
    setFieldErrors((prev) => ({ ...prev, location: "" }));
    try {
      const coords = await requestBrowserGps();
      setLat(coords.lat.toFixed(6));
      setLng(coords.lng.toFixed(6));
      if (!address.trim()) {
        setAddress("Current GPS pickup site");
      }
    } catch (err) {
      setFieldErrors((prev) => ({
        ...prev,
        location: err.message || "Could not read browser GPS.",
      }));
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const errs = {};
    setNonFieldErrors([]);
    setImageError("");

    if (!name.trim()) errs.name = "Material name is required.";
    const qtyNum = Number(quantity);
    if (!Number.isFinite(qtyNum) || qtyNum <= 0) errs.quantity = "Quantity must be greater than zero.";
    const origNum = Number(originalPrice);
    const sellNum = Number(sellingPrice);
    if (!Number.isFinite(origNum) || origNum <= 0) errs.original_price = "Original price must be > 0.";
    if (!Number.isFinite(sellNum) || sellNum <= 0) errs.selling_price = "Selling price must be > 0.";
    if (selectedFiles.length < 1 || selectedFiles.length > MAX_IMAGES) {
      setImageError("Please upload between 1 and 5 photos of your actual material.");
    } else {
      const badFile = selectedFiles.find((f) => checkFileCategoryMismatch(f.name, category));
      if (badFile) {
        const mismatch = checkFileCategoryMismatch(badFile.name, category);
        const expectedLabel = CATEGORY_INFO[category]?.label || category;
        setImageError(`"${badFile.name}" looks like a ${mismatch} photo, not ${expectedLabel}. Remove it or match the category.`);
      }
    }
    if (!confirmActualPhotos) {
      errs.confirm_actual_photos = "Please verify and confirm that the photos show the actual material you are selling.";
    }
    if (!confirmSiteAuthorization) {
      errs.confirm_site_authorization =
        "Please confirm you own or have explicit site-owner authorization to sell these construction site materials.";
    }
    if (siteProtection?.requires_pin && !siteAuthorizationPin.trim()) {
      errs.site_authorization_pin = `This pin falls inside "${siteProtection.site_name}". Enter the owner's Site Authorization PIN.`;
    }
    const latNum = Number(lat);
    const lngNum = Number(lng);
    if (!Number.isFinite(latNum) || !Number.isFinite(lngNum)) {
      errs.location = "Set a valid pickup location pin on the map.";
    }

    setFieldErrors(errs);
    const hasMismatch = selectedFiles.some((f) => checkFileCategoryMismatch(f.name, category));
    if (Object.keys(errs).length > 0 || selectedFiles.length < 1 || selectedFiles.length > MAX_IMAGES || hasMismatch) {
      return;
    }

    setSubmitting(true);
    const preparedFiles = await prepareImagesForUpload(selectedFiles);
    const fd = new FormData();
    fd.append("name", name.trim());
    fd.append("category", category);
    fd.append("condition", condition);
    fd.append("quantity", String(qtyNum));
    fd.append("unit", unit.trim() || "units");
    fd.append("original_price", String(origNum));
    fd.append("selling_price", String(sellNum));
    fd.append("lat", String(latNum));
    fd.append("lng", String(lngNum));
    fd.append("address", address.trim() || `${latNum.toFixed(4)}, ${lngNum.toFixed(4)}`);
    fd.append("site_name", siteName.trim());
    fd.append("uploader_role", uploaderRole);
    if (siteAuthorizationPin.trim()) {
      fd.append("site_authorization_pin", siteAuthorizationPin.trim());
    }
    fd.append("confirm_actual_photos", "on");
    fd.append("confirm_site_authorization", "on");
    preparedFiles.forEach((f) => fd.append("images", f));

    const res = await apiFetch("/api/materials/", { method: "POST", body: fd });
    setSubmitting(false);

    if (!res.ok || !res.data?.ok) {
      const serverErrs = res.data?.errors || res.data?.field_errors || {};
      const mapped = {};
      const nfe = [];
      Object.entries(serverErrs).forEach(([k, v]) => {
        const msg = Array.isArray(v) ? v.join(" ") : String(v);
        if (k === "__all__") nfe.push(msg);
        else mapped[k] = msg;
      });
      if (Object.keys(mapped).length) setFieldErrors(mapped);
      if (res.data?.non_field_errors) nfe.push(...res.data.non_field_errors);
      if (res.data?.image_errors) nfe.push(...res.data.image_errors);
      if (res.data?.error && nfe.length === 0) nfe.push(res.data.error);
      setNonFieldErrors(nfe.length ? nfe : ["Could not publish listing. Please verify all fields."]);
      return;
    }

    await refresh();
    router.push(`/materials/${res.data.material.id}`);
  };

  if (authLoading || !user) {
    return (
      <AppShell title="Sell leftover materials" greeting="Post surplus">
        <div className="state-box">Checking authentication...</div>
      </AppShell>
    );
  }

  if (!user.is_seller) {
    return (
      <AppShell title="Seller account required" greeting="Site anti-misuse protection">
        <div className="state-box">
          <h2 className="card-title" style={{ marginBottom: "0.4rem" }}>
            Only verified Seller accounts can publish site materials
          </h2>
          <p className="label-muted" style={{ margin: "0 auto 1rem", maxWidth: "460px" }}>
            To prevent unauthorized third-party uploads from construction sites, switch your account role to Seller
            and confirm site ownership before listing materials.
          </p>
          <div style={{ display: "flex", gap: "0.6rem", justifyContent: "center", flexWrap: "wrap" }}>
            <Link href="/choose-role" className="btn btn-primary btn-sm">
              Switch to Seller Role
            </Link>
            <Link href="/browse" className="btn btn-secondary btn-sm">
              Back to Browse
            </Link>
          </div>
        </div>
      </AppShell>
    );
  }

  const currency = config?.currency_symbol || "₹";
  const origNum = Number(originalPrice) || 0;
  const sellNum = Number(sellingPrice) || 0;
  const savingsPct =
    origNum > 0 && sellNum > 0 && sellNum <= origNum
      ? Math.round(((origNum - sellNum) / origNum) * 100)
      : 0;
  const categoryLabel = CATEGORIES.find(([slug]) => slug === category)?.[1] || "Other";

  return (
    <AppShell
      title="Sell leftover materials"
      greeting="Post excess stock within 20 km"
      badge="Seller listing"
    >
      {nonFieldErrors.length > 0 ? (
        <div className="alert-inline" role="alert" style={{ marginBottom: "1.1rem" }}>
          {nonFieldErrors.map((err, idx) => (
            <div key={idx}>{err}</div>
          ))}
        </div>
      ) : null}

      <form className="sell-layout" onSubmit={handleSubmit} noValidate>
        <div className="sell-stack">
          <section className="card">
            <p className="eyebrow">STEP 1</p>
            <h2 className="card-title" style={{ marginBottom: "1rem" }}>
              Material details &amp; pricing
            </h2>

            <div className="form-grid">
              <div>
                <label htmlFor="sell-name">Material Name</label>
                <input
                  id="sell-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Kajaria Matt Grey Porcelain Tiles (30 boxes)"
                  required
                />
                {fieldErrors.name ? <p className="field-error">{fieldErrors.name}</p> : null}
              </div>

              <div className="form-row-2">
                <div>
                  <label htmlFor="sell-category">Category</label>
                  <select id="sell-category" value={category} onChange={(e) => setCategory(e.target.value)}>
                    {CATEGORIES.map(([slug, label]) => (
                      <option key={slug} value={slug}>
                        {label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="sell-condition">Condition</label>
                  <select id="sell-condition" value={condition} onChange={(e) => setCondition(e.target.value)}>
                    {CONDITIONS.map((cond) => (
                      <option key={cond} value={cond}>
                        {cond}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="form-row-2">
                <div>
                  <label htmlFor="sell-qty">Quantity Available</label>
                  <input
                    id="sell-qty"
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                    placeholder="e.g. 240"
                    required
                  />
                  {fieldErrors.quantity ? <p className="field-error">{fieldErrors.quantity}</p> : null}
                </div>
                <div>
                  <label htmlFor="sell-unit">Unit</label>
                  <input
                    id="sell-unit"
                    type="text"
                    list="unit-suggestions"
                    value={unit}
                    onChange={(e) => setUnit(e.target.value)}
                    placeholder="sq.ft, bags, pieces, kg"
                    required
                  />
                  <datalist id="unit-suggestions">
                    <option value="sq.ft" />
                    <option value="bags" />
                    <option value="pieces" />
                    <option value="kg" />
                    <option value="meters" />
                    <option value="boxes" />
                  </datalist>
                </div>
              </div>

              <div className="form-row-2">
                <div>
                  <label htmlFor="sell-orig">Original Retail Total ({currency})</label>
                  <input
                    id="sell-orig"
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={originalPrice}
                    onChange={(e) => setOriginalPrice(e.target.value)}
                    placeholder="e.g. 12000"
                    required
                  />
                  <span className="field-hint">Baseline used for buyer savings calculation.</span>
                  {fieldErrors.original_price ? <p className="field-error">{fieldErrors.original_price}</p> : null}
                </div>
                <div>
                  <label htmlFor="sell-price">Your Selling Price ({currency})</label>
                  <input
                    id="sell-price"
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={sellingPrice}
                    onChange={(e) => setSellingPrice(e.target.value)}
                    placeholder="e.g. 6800"
                    required
                  />
                  <span className="field-hint">Total price for the listed quantity.</span>
                  {fieldErrors.selling_price ? <p className="field-error">{fieldErrors.selling_price}</p> : null}
                </div>
              </div>
            </div>
          </section>

          <section className="card">
            <p className="eyebrow">STEP 2</p>
            <h2 className="card-title" style={{ marginBottom: "0.4rem" }}>
              Photos (1 to 5 images)
            </h2>
            <p className="field-hint" style={{ margin: "0 0 0.9rem" }}>
              Upload real photos of the exact material; tiles must show tiles, cement must show cement.
            </p>

            <div
              className="dropzone"
              tabIndex={0}
              role="button"
              aria-label="Upload 1 to 5 material photos"
              onClick={() => fileInputRef.current?.click()}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                addFiles(e.dataTransfer.files);
              }}
            >
              <p style={{ margin: "0 0 0.25rem", fontWeight: 500 }}>Drag &amp; drop photos here, or click to browse</p>
              <p className="field-hint" style={{ margin: 0 }}>
                JPG, PNG, or WebP &bull; Max 5 MB each &bull; First image becomes main cover
              </p>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                hidden
                onChange={(e) => {
                  addFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>

            {imageError ? <p className="field-error">{imageError}</p> : null}

            {filePreviews.length > 0 ? (
              <div className="thumb-grid">
                {filePreviews.map((p, idx) => (
                  <div className="thumb-item" key={`${p.name}-${idx}`}>
                    <img src={p.url} alt={`Selected photo ${idx + 1}`} />
                    {idx === 0 ? <span className="thumb-badge">Main</span> : null}
                    <button
                      type="button"
                      className="thumb-remove"
                      aria-label="Remove photo"
                      onClick={() => removeFileAt(idx)}
                    >
                      &times;
                    </button>
                  </div>
                ))}
              </div>
            ) : null}

            <MaterialPhotoVerifier category={category} files={selectedFiles} existingCount={0} />

            <div className="checkbox-row" style={{ marginTop: "1rem" }}>
              <input
                id="sell-confirm-photos"
                type="checkbox"
                checked={confirmActualPhotos}
                onChange={(e) => setConfirmActualPhotos(e.target.checked)}
              />
              <label htmlFor="sell-confirm-photos">
                I verified that these photos clearly show the actual {categoryLabel} I am selling.
              </label>
            </div>
            {fieldErrors.confirm_actual_photos ? (
              <p className="field-error">{fieldErrors.confirm_actual_photos}</p>
            ) : null}
          </section>

          <section className="card">
            <p className="eyebrow">STEP 3</p>
            <h2 className="card-title" style={{ marginBottom: "0.4rem" }}>
              Construction site pickup &amp; authorization
            </h2>
            <p className="field-hint" style={{ margin: "0 0 1rem" }}>
              Site pins are shielded to an approximate neighborhood zone in public search. Protect your site with a PIN
              in <Link href="/my-listings">My Listings</Link> to block unauthorized third-party uploads.
            </p>

            <div className="form-grid">
              <div className="form-row-2">
                <div>
                  <label htmlFor="sell-site-name">Construction Site / Project Name</label>
                  <input
                    id="sell-site-name"
                    type="text"
                    value={siteName}
                    onChange={(e) => setSiteName(e.target.value)}
                    placeholder="e.g. Prestige Lakeside Phase 2 (Block B)"
                  />
                  {fieldErrors.site_name ? <p className="field-error">{fieldErrors.site_name}</p> : null}
                </div>
                <div>
                  <label htmlFor="sell-uploader-role">Your Role on Site</label>
                  <select
                    id="sell-uploader-role"
                    value={uploaderRole}
                    onChange={(e) => setUploaderRole(e.target.value)}
                  >
                    {UPLOADER_ROLES.map(([val, label]) => (
                      <option key={val} value={val}>
                        {label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="sell-address">Address / Area</label>
                <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
                  <div style={{ flex: 1, minWidth: "220px" }}>
                    <input
                      id="sell-address"
                      type="text"
                      value={address}
                      onChange={(e) => setAddress(e.target.value)}
                      placeholder="Street, neighborhood, or landmark"
                    />
                  </div>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={handleUseGps}>
                    Use GPS Location
                  </button>
                </div>
                {fieldErrors.location ? <p className="field-error">{fieldErrors.location}</p> : null}
              </div>

              <div className="map-shell">
                <MapWidget
                  apiKey={config?.google_maps_api_key || ""}
                  lat={lat || config?.default_location?.lat || 12.9716}
                  lng={lng || config?.default_location?.lng || 77.5946}
                  draggable
                  onPickCoords={(pickedLat, pickedLng, pickedAddress) => {
                    setLat(pickedLat.toFixed(6));
                    setLng(pickedLng.toFixed(6));
                    if (pickedAddress) setAddress(pickedAddress);
                  }}
                />
              </div>

              <div className="form-row-2">
                <div>
                  <label htmlFor="sell-lat">Latitude</label>
                  <input
                    id="sell-lat"
                    type="number"
                    step="0.000001"
                    value={lat}
                    onChange={(e) => setLat(e.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="sell-lng">Longitude</label>
                  <input
                    id="sell-lng"
                    type="number"
                    step="0.000001"
                    value={lng}
                    onChange={(e) => setLng(e.target.value)}
                  />
                </div>
              </div>

              {siteProtection?.protected ? (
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
                    <>
                      <p style={{ margin: "0 0 0.5rem", fontSize: "13px", fontWeight: 600, color: "var(--rust)" }}>
                        Protected construction site detected: &ldquo;{siteProtection.site_name}&rdquo;
                      </p>
                      <label htmlFor="sell-site-pin">Site Authorization PIN (from site owner)</label>
                      <input
                        id="sell-site-pin"
                        type="password"
                        value={siteAuthorizationPin}
                        onChange={(e) => setSiteAuthorizationPin(e.target.value)}
                        placeholder="Enter 4+ character Site Authorization PIN"
                      />
                      {fieldErrors.site_authorization_pin ? (
                        <p className="field-error">{fieldErrors.site_authorization_pin}</p>
                      ) : null}
                    </>
                  )}
                </div>
              ) : null}

              <div className="checkbox-row">
                <input
                  id="sell-confirm-auth"
                  type="checkbox"
                  checked={confirmSiteAuthorization}
                  onChange={(e) => setConfirmSiteAuthorization(e.target.checked)}
                />
                <label htmlFor="sell-confirm-auth">
                  I confirm I own these materials or have explicit authorization from the construction site owner /
                  contractor to list and release them.
                </label>
              </div>
              {fieldErrors.confirm_site_authorization ? (
                <p className="field-error">{fieldErrors.confirm_site_authorization}</p>
              ) : null}
            </div>
          </section>

          <div style={{ display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Publishing..." : "Publish Listing"}
            </button>
            <Link href="/browse" className="btn btn-secondary">
              Cancel
            </Link>
          </div>
        </div>

        <aside className="sell-preview-sticky" aria-label="Live listing preview">
          <div className="card">
            <div className="card-head" style={{ marginBottom: "0.75rem" }}>
              <div>
                <p className="eyebrow">LIVE CARD PREVIEW</p>
                <h2 className="card-title">Listing preview</h2>
              </div>
            </div>

            <article className="listing-card" style={{ boxShadow: "none" }}>
              <div className="listing-thumb-link">
                <div className="media-4-3">
                  {filePreviews[0] ? (
                    <img src={filePreviews[0].url} alt="Listing preview" />
                  ) : (
                    <CategoryPlaceholder category={category} />
                  )}
                </div>
                <span className={`cond-chip cond-chip--${condition.toLowerCase()} badge-top-left`}>
                  {condition}
                </span>
                <span className="pill badge-bottom-left">
                  <span className="pill-dot" aria-hidden="true" />
                  Pickup pin set
                </span>
              </div>

              <div className="listing-body">
                <p className="eyebrow" style={{ marginBottom: 0 }}>
                  {categoryLabel}
                </p>
                <h3 className="listing-title">{name.trim() || "Your material listing title"}</h3>

                <div className="listing-price-row">
                  <span className="listing-price">
                    {currency}
                    {Math.round(sellNum)}
                  </span>
                  <span className="listing-strike">
                    {currency}
                    {Math.round(origNum)}
                  </span>
                  <span className="delta-pill delta-pill--green">{savingsPct}% off</span>
                </div>

                <p className="label-muted" style={{ margin: 0 }}>
                  {quantity || "0"} {unit || "units"}
                </p>

                <div className="listing-actions">
                  <div className="contact-icon-group">
                    <span className="icon-btn icon-btn--sm" aria-hidden="true">
                      Call
                    </span>
                    <span className="icon-btn icon-btn--sm" aria-hidden="true">
                      WA
                    </span>
                  </div>
                  <span className="btn btn-secondary btn-sm">Inspect &rarr;</span>
                </div>
              </div>
            </article>
          </div>

          <div className="card card--cream">
            <p className="eyebrow">PHOTO CHECKLIST</p>
            <h3 className="card-title" style={{ fontSize: "17px", marginBottom: "0.5rem" }}>
              Tips for faster local pickup
            </h3>
            <ul className="label-muted" style={{ margin: 0, paddingLeft: "1.1rem", display: "grid", gap: "0.35rem" }}>
              <li>Show the actual stacked boxes, bags, or bars in daylight.</li>
              <li>Include one wide shot and one label/grade close-up.</li>
              <li>First photo appears as the 4:3 card cover in search results.</li>
            </ul>
          </div>
        </aside>
      </form>
    </AppShell>
  );
}
