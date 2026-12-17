"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import ListingCard from "@/components/ListingCard";
import MapWidget, { requestBrowserGps } from "@/components/MapWidget";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";

function BrowseContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, loading: authLoading, config } = useAuth();

  const initialQ = searchParams.get("q") || "";
  const initialCategory = searchParams.get("category") || "";
  const initialSort = searchParams.get("sort") || "distance";
  const initialPage = Number(searchParams.get("page") || 1) || 1;

  const [q, setQ] = useState(initialQ);
  const [category, setCategory] = useState(initialCategory);
  const [sort, setSort] = useState(initialSort);
  const [page, setPage] = useState(initialPage);

  const [lat, setLat] = useState(searchParams.get("lat") || "");
  const [lng, setLng] = useState(searchParams.get("lng") || "");
  const [address, setAddress] = useState(searchParams.get("address") || "");

  const [showManualCoords, setShowManualCoords] = useState(false);
  const [manualLat, setManualLat] = useState("");
  const [manualLng, setManualLng] = useState("");
  const [viewMode, setViewMode] = useState("grid");

  const [results, setResults] = useState([]);
  const [categories, setCategories] = useState([
    { slug: "tiles", label: "Tiles" },
    { slug: "cement", label: "Cement" },
    { slug: "bricks", label: "Bricks" },
    { slug: "steel", label: "Steel" },
    { slug: "pipes", label: "Pipes" },
    { slug: "other", label: "Other" },
  ]);
  const [count, setCount] = useState(0);
  const [pages, setPages] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [buyerLocation, setBuyerLocation] = useState(null);
  const [mapPins, setMapPins] = useState([]);

  const [vehicleDefaults, setVehicleDefaults] = useState({
    bike: { label: "Bike / Two-Wheeler", per_km_rate: 12, min_fare: 60 },
    auto: { label: "Auto / Three-Wheeler", per_km_rate: 20, min_fare: 150 },
    "mini-truck": { label: "Mini-Truck", per_km_rate: 35, min_fare: 400 },
  });
  const [calcMatId, setCalcMatId] = useState("");
  const [calcQty, setCalcQty] = useState("");
  const [calcVehicle, setCalcVehicle] = useState("auto");
  const [calcRate, setCalcRate] = useState("20");
  const [calcMinFare, setCalcMinFare] = useState("150");
  const [calcNewUnit, setCalcNewUnit] = useState("");
  const [calcStatus, setCalcStatus] = useState("empty");
  const [calcError, setCalcError] = useState("");
  const [calcResult, setCalcResult] = useState(null);

  const [fetching, setFetching] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");
  const [rateLimited, setRateLimited] = useState(false);
  const [gpsStatus, setGpsStatus] = useState("");

  const debounceRef = useRef(null);
  const didSyncUrlRef = useRef(false);
  const calcMatIdRef = useRef("");
  const calcVehicleRef = useRef("auto");
  const calcTouchedRef = useRef(false);

  useEffect(() => {
    calcMatIdRef.current = calcMatId;
  }, [calcMatId]);

  useEffect(() => {
    calcVehicleRef.current = calcVehicle;
  }, [calcVehicle]);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login?next=/browse");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    const paramQ = searchParams.get("q") || "";
    const paramCat = searchParams.get("category") || "";
    const paramSort = searchParams.get("sort") || "distance";
    if (didSyncUrlRef.current) {
      setQ(paramQ);
      setCategory(paramCat);
      setSort(paramSort);
      setPage(1);
    }
    didSyncUrlRef.current = true;
  }, [searchParams]);

  const loadListings = useCallback(
    async (opts = {}) => {
      if (!user) return;
      const queryQ = opts.q !== undefined ? opts.q : q;
      const queryCat = opts.category !== undefined ? opts.category : category;
      const querySort = opts.sort !== undefined ? opts.sort : sort;
      const queryPage = opts.page !== undefined ? opts.page : page;
      const queryLat = opts.lat !== undefined ? opts.lat : lat;
      const queryLng = opts.lng !== undefined ? opts.lng : lng;
      const queryAddr = opts.address !== undefined ? opts.address : address;

      setFetching(true);
      setErrorMsg("");
      setRateLimited(false);

      const params = new URLSearchParams();
      if (queryQ.trim()) params.set("q", queryQ.trim());
      if (queryCat) params.set("category", queryCat);
      if (querySort) params.set("sort", querySort);
      if (queryPage > 1) params.set("page", String(queryPage));
      if (queryLat !== "" && queryLng !== "") {
        params.set("lat", String(queryLat));
        params.set("lng", String(queryLng));
      }
      if (queryAddr.trim()) params.set("address", queryAddr.trim());

      const res = await apiFetch(`/api/materials/?${params.toString()}`);
      setFetching(false);

      if (res.status === 401) {
        router.replace("/login?next=/browse");
        return;
      }
      if (res.status === 429) {
        setRateLimited(true);
        return;
      }
      if (!res.ok || !res.data?.ok) {
        setErrorMsg(res.data?.error || "Could not load nearby listings right now.");
        return;
      }

      const nextResults = res.data.results || [];
      setResults(nextResults);
      setCount(res.data.count || 0);
      setPages(res.data.pages || 1);
      setHasNext(Boolean(res.data.has_next));
      setHasPrevious(Boolean(res.data.has_previous));
      if (res.data.categories) setCategories(res.data.categories);
      if (res.data.vehicle_defaults) {
        setVehicleDefaults(res.data.vehicle_defaults);
        const activeInfo = res.data.vehicle_defaults[calcVehicleRef.current];
        if (activeInfo && !calcTouchedRef.current) {
          setCalcRate(String(activeInfo.per_km_rate));
          setCalcMinFare(String(activeInfo.min_fare));
        }
      }
      if (nextResults.length > 0 && !nextResults.some((item) => String(item.id) === String(calcMatIdRef.current))) {
        setCalcMatId(String(nextResults[0].id));
        setCalcQty(String(nextResults[0].quantity));
        setCalcStatus("empty");
        setCalcResult(null);
      }
      if (res.data.buyer_location) {
        setBuyerLocation(res.data.buyer_location);
        if (res.data.buyer_location.lat !== undefined) {
          setManualLat((prev) => prev || String(res.data.buyer_location.lat));
          setManualLng((prev) => prev || String(res.data.buyer_location.lng));
        }
      }
      setMapPins(res.data.map_pins || []);
    },
    [user, q, category, sort, page, lat, lng, address, router]
  );

  useEffect(() => {
    if (!user) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      loadListings();
    }, 300);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [user, q, category, sort, page, lat, lng, loadListings]);

  const handleUseGps = async () => {
    setGpsStatus("Detecting GPS...");
    try {
      const coords = await requestBrowserGps();
      const newLat = coords.lat.toFixed(6);
      const newLng = coords.lng.toFixed(6);
      setLat(newLat);
      setLng(newLng);
      setManualLat(newLat);
      setManualLng(newLng);
      setAddress("Current GPS location");
      setPage(1);
      setGpsStatus("");
    } catch (err) {
      setGpsStatus(err.message || "GPS unavailable");
    }
  };

  const handleApplyCoords = () => {
    const parsedLat = Number(manualLat);
    const parsedLng = Number(manualLng);
    if (
      !Number.isFinite(parsedLat) ||
      !Number.isFinite(parsedLng) ||
      parsedLat < -90 ||
      parsedLat > 90 ||
      parsedLng < -180 ||
      parsedLng > 180
    ) {
      setGpsStatus("Enter valid latitude (-90..90) and longitude (-180..180).");
      return;
    }
    setGpsStatus("");
    setLat(String(parsedLat));
    setLng(String(parsedLng));
    setAddress(address.trim() || `${parsedLat.toFixed(4)}, ${parsedLng.toFixed(4)}`);
    setPage(1);
  };

  const selectedCalcMaterial = results.find((item) => String(item.id) === String(calcMatId)) || results[0] || null;

  const handleSelectForCalc = (item) => {
    setCalcMatId(String(item.id));
    setCalcQty(String(item.quantity));
    setCalcNewUnit("");
    setCalcError("");
    setCalcResult(null);
    setCalcStatus("empty");
    const panel = document.getElementById("browse-calculator-panel");
    if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const handleCalcVehicleChange = (nextVehicle) => {
    calcTouchedRef.current = true;
    setCalcVehicle(nextVehicle);
    const info = vehicleDefaults[nextVehicle];
    if (info) {
      setCalcRate(String(info.per_km_rate));
      setCalcMinFare(String(info.min_fare));
    }
  };

  const runBrowseCalculator = async (e) => {
    if (e) e.preventDefault();
    if (!selectedCalcMaterial) return;
    setCalcError("");

    const qtyNum = Number(calcQty);
    const rateNum = Number(calcRate);
    const fareNum = Number(calcMinFare);
    if (!Number.isFinite(qtyNum) || qtyNum <= 0 || qtyNum > Number(selectedCalcMaterial.quantity)) {
      setCalcError(`Quantity needed must be between 0.01 and ${selectedCalcMaterial.quantity} ${selectedCalcMaterial.unit}.`);
      setCalcStatus("error");
      return;
    }
    if (!Number.isFinite(rateNum) || rateNum < 0 || !Number.isFinite(fareNum) || fareNum < 0) {
      setCalcError("Per-km rate and minimum fare must be zero or positive.");
      setCalcStatus("error");
      return;
    }

    setCalcStatus("loading");
    const payload = {
      material_id: selectedCalcMaterial.id,
      quantity_needed: qtyNum,
      vehicle: calcVehicle,
      per_km_rate: rateNum,
      min_fare: fareNum,
      buyer_lat: lat !== "" ? Number(lat) : buyerLocation?.lat,
      buyer_lng: lng !== "" ? Number(lng) : buyerLocation?.lng,
    };
    if (calcNewUnit.trim() !== "") {
      payload.new_price_per_unit = Number(calcNewUnit);
    }

    const res = await apiFetch("/api/calculator/estimate/", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    if (!res.ok || !res.data?.ok) {
      setCalcError(res.data?.error || "Unable to compute savings estimate.");
      setCalcStatus("error");
      return;
    }
    setCalcResult(res.data.estimate);
    setCalcStatus("result");
  };

  if (authLoading || !user) {
    return (
      <AppShell title="Browse nearby surplus" greeting="Marketplace search">
        <div className="state-box">Checking authentication...</div>
      </AppShell>
    );
  }

  const currency = config?.currency_symbol || "₹";
  const radiusKm = Math.round(config?.search_radius_km || 20);
  const defaultLoc = config?.default_location || {};
  const activeAddress = buyerLocation?.address || address || defaultLoc.address || "Your area";

  return (
    <AppShell
      title="Browse nearby surplus"
      greeting={`Materials within ${radiusKm} km`}
      badge={`Within ${radiusKm} km`}
      buyerLocation={buyerLocation || { address: activeAddress }}
      searchInitial={q}
    >
      <section className="card filter-card" aria-label="Search and filter listings">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            loadListings({ page: 1 });
          }}
        >
          <div className="filter-grid">
            <div>
              <label htmlFor="filter-q" className="skip-link">
                Keyword
              </label>
              <input
                type="text"
                id="filter-q"
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  setPage(1);
                }}
                placeholder="Search tiles, cement, bricks, rebar..."
              />
            </div>

            <div>
              <label htmlFor="filter-sort" className="skip-link">
                Sort by
              </label>
              <select
                id="filter-sort"
                value={sort}
                onChange={(e) => {
                  setSort(e.target.value);
                  setPage(1);
                }}
              >
                <option value="distance">Nearest First (Road)</option>
                <option value="price_asc">Price: Low to High</option>
                <option value="price_desc">Price: High to Low</option>
                <option value="newest">Newest Posted</option>
              </select>
            </div>

            <button type="submit" className="btn btn-primary">
              Apply
            </button>
          </div>
        </form>

        <div className="cat-chips-row" role="group" aria-label="Filter by category">
          <button
            type="button"
            className={`cat-chip ${!category ? "is-active" : ""}`}
            onClick={() => {
              setCategory("");
              setPage(1);
            }}
          >
            All
          </button>
          {categories.map((cat) => (
            <button
              key={cat.slug}
              type="button"
              className={`cat-chip ${category === cat.slug ? "is-active" : ""}`}
              onClick={() => {
                setCategory(cat.slug);
                setPage(1);
              }}
            >
              {cat.label}
            </button>
          ))}
        </div>

        <div className="location-bar">
          <div className="label-muted">
            Showing within <strong style={{ color: "var(--text)" }}>{radiusKm} km</strong> of{" "}
            <strong style={{ color: "var(--text)" }}>{activeAddress}</strong>
            {buyerLocation?.is_default ? <span> (default area)</span> : null}
            {gpsStatus ? <span style={{ marginLeft: "0.5rem", color: "var(--rust)" }}>{gpsStatus}</span> : null}
          </div>

          <div className="location-controls">
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleUseGps}>
              Use my location
            </button>
            <input
              type="text"
              style={{ width: "auto", minWidth: "200px", padding: "0.42rem 0.8rem" }}
              placeholder="Search area or street..."
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              aria-label="Manual location label"
            />
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setShowManualCoords((prev) => !prev)}
            >
              Coords
            </button>
          </div>
        </div>

        {showManualCoords ? (
          <div className="location-bar">
            <div className="location-controls">
              <label style={{ margin: 0 }}>
                Lat{" "}
                <input
                  type="number"
                  step="0.0001"
                  style={{ width: "115px", display: "inline-block" }}
                  value={manualLat}
                  onChange={(e) => setManualLat(e.target.value)}
                />
              </label>
              <label style={{ margin: 0 }}>
                Lng{" "}
                <input
                  type="number"
                  step="0.0001"
                  style={{ width: "115px", display: "inline-block" }}
                  value={manualLng}
                  onChange={(e) => setManualLng(e.target.value)}
                />
              </label>
              <button type="button" className="btn btn-primary btn-sm" onClick={handleApplyCoords}>
                Set Coordinates
              </button>
            </div>
          </div>
        ) : null}
      </section>

      {rateLimited ? (
        <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
          Too many search requests. Please wait a moment before searching again.
        </div>
      ) : null}

      <div className="browse-toolbar">
        <p className="label-muted" style={{ margin: 0 }}>
          <strong style={{ color: "var(--text)" }}>{count}</strong> listing{count === 1 ? "" : "s"} within{" "}
          {radiusKm} km
        </p>

        <div className="view-toggle" role="group" aria-label="Results view mode">
          <button
            type="button"
            className={`view-toggle-btn ${viewMode === "grid" ? "is-active" : ""}`}
            onClick={() => setViewMode("grid")}
          >
            Grid
          </button>
          <button
            type="button"
            className={`view-toggle-btn ${viewMode === "map" ? "is-active" : ""}`}
            onClick={() => setViewMode("map")}
          >
            Map
          </button>
        </div>
      </div>

      {errorMsg ? (
        <div className="state-box" style={{ marginBottom: "1rem" }}>
          <p style={{ marginTop: 0 }}>{errorMsg}</p>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => loadListings()}>
            Retry Search
          </button>
        </div>
      ) : null}

      {fetching ? (
        <div className="listings-grid" aria-hidden="true" style={{ marginBottom: "1rem" }}>
          <div className="skeleton-card" />
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      ) : viewMode === "map" ? (
        <section className="card" style={{ marginBottom: "1rem" }}>
          <MapWidget
            apiKey={config?.google_maps_api_key || ""}
            lat={buyerLocation?.lat ?? defaultLoc.lat ?? 12.9716}
            lng={buyerLocation?.lng ?? defaultLoc.lng ?? 77.5946}
            pins={mapPins}
            currency={currency}
            tall
          />
        </section>
      ) : results.length === 0 ? (
        <div className="state-box">
          <h2 className="card-title" style={{ marginBottom: "0.4rem" }}>
            No surplus listings match within {radiusKm} km
          </h2>
          <p className="label-muted" style={{ margin: "0 auto 1rem", maxWidth: "420px" }}>
            Try clearing filters, updating your GPS coordinates, or posting leftover materials nearby.
          </p>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              setQ("");
              setCategory("");
              setSort("distance");
              setPage(1);
            }}
          >
            Reset Filters
          </button>
        </div>
      ) : (
        <>
          <div className="listings-grid">
            {results.map((item) => (
              <ListingCard
                key={item.id}
                item={item}
                currency={currency}
                showDistance
                onCalculate={handleSelectForCalc}
              />
            ))}
          </div>

          <section
            id="browse-calculator-panel"
            className="card"
            style={{ marginTop: "1.25rem" }}
            aria-labelledby="browse-calc-heading"
          >
            <div className="card-head">
              <div>
                <p className="eyebrow">TRANSPORT COST &amp; SAVINGS CHECK</p>
                <div className="card-title-row">
                  <h2 className="card-title" id="browse-calc-heading">
                    Calculate delivery &amp; net savings
                  </h2>
                  <span className="info-dot" title="transport = max(min fare, road km x per-km rate)">
                    i
                  </span>
                </div>
              </div>
              {selectedCalcMaterial ? (
                <span className="pill pill--soft">
                  Selected: {selectedCalcMaterial.name}
                </span>
              ) : null}
            </div>

            {selectedCalcMaterial ? (
              <div className="detail-layout" style={{ gridTemplateColumns: "1.15fr 1fr" }}>
                <form className="form-grid" onSubmit={runBrowseCalculator} noValidate>
                  <div>
                    <label htmlFor="browse-calc-listing">Material Listing</label>
                    <select
                      id="browse-calc-listing"
                      value={selectedCalcMaterial.id}
                      onChange={(e) => {
                        const chosen = results.find((r) => String(r.id) === e.target.value);
                        if (chosen) handleSelectForCalc(chosen);
                      }}
                    >
                      {results.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name} — {currency}
                          {Math.round(item.selling_price)} ({item.quantity} {item.unit})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="form-row-2">
                    <div>
                      <label htmlFor="browse-calc-qty">Quantity Needed ({selectedCalcMaterial.unit})</label>
                      <input
                        id="browse-calc-qty"
                        type="number"
                        step="0.01"
                        min="0.01"
                        max={selectedCalcMaterial.quantity}
                        value={calcQty}
                        onChange={(e) => setCalcQty(e.target.value)}
                      />
                    </div>
                    <div>
                      <label htmlFor="browse-calc-vehicle">Vehicle</label>
                      <select
                        id="browse-calc-vehicle"
                        value={calcVehicle}
                        onChange={(e) => handleCalcVehicleChange(e.target.value)}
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
                      <label htmlFor="browse-calc-rate">Per-km Rate ({currency})</label>
                      <input
                        id="browse-calc-rate"
                        type="number"
                        step="0.5"
                        min="0"
                        value={calcRate}
                        onChange={(e) => {
                          calcTouchedRef.current = true;
                          setCalcRate(e.target.value);
                        }}
                      />
                    </div>
                    <div>
                      <label htmlFor="browse-calc-min-fare">Min Fare ({currency})</label>
                      <input
                        id="browse-calc-min-fare"
                        type="number"
                        step="1"
                        min="0"
                        value={calcMinFare}
                        onChange={(e) => {
                          calcTouchedRef.current = true;
                          setCalcMinFare(e.target.value);
                        }}
                      />
                    </div>
                  </div>

                  <div>
                    <label htmlFor="browse-calc-new-unit">
                      New Retail Price / {selectedCalcMaterial.unit} (optional)
                    </label>
                    <input
                      id="browse-calc-new-unit"
                      type="number"
                      step="0.01"
                      min="0.01"
                      value={calcNewUnit}
                      onChange={(e) => setCalcNewUnit(e.target.value)}
                      placeholder={`Default: ${currency}${selectedCalcMaterial.unit_original_price}`}
                    />
                  </div>

                  <button
                    type="submit"
                    className="btn btn-primary"
                    disabled={calcStatus === "loading"}
                  >
                    {calcStatus === "loading" ? "Calculating..." : "Calculate Savings"}
                  </button>
                </form>

                <div>
                  {calcStatus === "empty" ? (
                    <div className="inner-block" style={{ textAlign: "center", height: "100%", display: "grid", placeItems: "center" }}>
                      <p className="label-muted" style={{ margin: 0 }}>
                        Choose a listing or click <strong>Calculate</strong> on any card to compute road transport cost and verdict.
                      </p>
                    </div>
                  ) : null}

                  {calcStatus === "loading" ? (
                    <div className="inner-block" style={{ textAlign: "center" }}>
                      <p className="label-muted" style={{ margin: 0 }}>
                        Calculating road distance &amp; savings...
                      </p>
                    </div>
                  ) : null}

                  {calcStatus === "error" ? (
                    <div className="alert-inline">
                      <p style={{ margin: "0 0 0.6rem" }}>{calcError}</p>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => runBrowseCalculator()}>
                        Retry
                      </button>
                    </div>
                  ) : null}

                  {calcStatus === "result" && calcResult ? (
                    <div className="calc-metrics" style={{ marginTop: 0 }}>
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
                </div>
              </div>
            ) : null}
          </section>

          {pages > 1 ? (
            <nav className="pagination" aria-label="Search results pagination">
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
      )}
    </AppShell>
  );
}

export default function BrowsePage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Browse nearby surplus" greeting="Loading marketplace...">
          <div className="state-box">Loading browse view...</div>
        </AppShell>
      }
    >
      <BrowseContent />
    </Suspense>
  );
}
