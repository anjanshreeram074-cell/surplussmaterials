(function () {
  "use strict";

  const form = document.getElementById("browse-filter-form");
  if (!form) return;

  const qInput = document.getElementById("filter-q");
  const catInput = document.getElementById("filter-category");
  const sortSelect = document.getElementById("filter-sort");
  const latInput = document.getElementById("browse-lat");
  const lngInput = document.getElementById("browse-lng");
  const addrInput = document.getElementById("browse-address");
  const activeLocLabel = document.getElementById("active-location-label");
  const resultsWrap = document.getElementById("browse-results-wrap");
  const skeletons = document.getElementById("browse-skeletons");
  const errorBox = document.getElementById("browse-error");
  const retryBtn = document.getElementById("browse-retry-btn");
  const countLabel = document.getElementById("results-count-label");
  const paginationNav = document.getElementById("browse-pagination");
  const gpsBtn = document.getElementById("use-gps-btn");
  const addressSearch = document.getElementById("browse-address-input");
  const toggleCoordsBtn = document.getElementById("toggle-manual-coords");
  const coordsBox = document.getElementById("manual-coords-box");
  const manualLat = document.getElementById("manual-lat-input");
  const manualLng = document.getElementById("manual-lng-input");
  const applyCoordsBtn = document.getElementById("apply-manual-coords");

  const gridViewBtn = document.getElementById("view-grid-btn");
  const mapViewBtn = document.getElementById("view-map-btn");
  const mapPanel = document.getElementById("browse-map-panel");
  const browseMapEl = document.getElementById("browse-map");
  const initialPinsEl = document.getElementById("browse-map-pins");
  const catChips = document.querySelectorAll(".cat-chip[data-category]");

  let currentPage = 1;
  let debounceTimer = null;
  let currentPins = [];
  if (initialPinsEl) {
    try {
      currentPins = JSON.parse(initialPinsEl.textContent);
    } catch (_e) {
      currentPins = [];
    }
  }

  function renderMapPins() {
    if (browseMapEl && window.BuildBackMaps) {
      window.BuildBackMaps.renderPinsMap(
        browseMapEl,
        latInput.value,
        lngInput.value,
        currentPins
      );
    }
  }

  function setViewMode(mode) {
    const isMap = mode === "map";
    if (gridViewBtn) gridViewBtn.classList.toggle("is-active", !isMap);
    if (mapViewBtn) mapViewBtn.classList.toggle("is-active", isMap);
    if (mapPanel) mapPanel.hidden = !isMap;
    if (resultsWrap) resultsWrap.hidden = isMap;
    if (paginationNav && isMap) {
      paginationNav.dataset.wasHidden = paginationNav.hidden ? "1" : "0";
      paginationNav.hidden = true;
    } else if (paginationNav && !isMap && paginationNav.dataset.wasHidden === "0") {
      paginationNav.hidden = false;
    }
    if (isMap) renderMapPins();
  }

  if (gridViewBtn && mapViewBtn) {
    gridViewBtn.addEventListener("click", () => setViewMode("grid"));
    mapViewBtn.addEventListener("click", () => setViewMode("map"));
  }

  function buildParams(page) {
    const params = new URLSearchParams();
    if (qInput.value.trim()) params.set("q", qInput.value.trim());
    if (catInput.value) params.set("category", catInput.value);
    if (sortSelect.value) params.set("sort", sortSelect.value);
    if (latInput.value && lngInput.value) {
      params.set("lat", latInput.value);
      params.set("lng", lngInput.value);
    }
    if (addrInput.value) params.set("address", addrInput.value);
    params.set("page", String(page));
    return params;
  }

  async function fetchListings(page = 1) {
    currentPage = page;
    const params = buildParams(page);
    const ajaxParams = new URLSearchParams(params);
    ajaxParams.set("format", "json");

    errorBox.hidden = true;
    skeletons.hidden = false;
    resultsWrap.style.opacity = "0.4";

    try {
      const resp = await fetch(`${form.action}?${ajaxParams.toString()}`, {
        headers: { "X-Requested-With": "XMLHttpRequest" },
      });
      if (resp.status === 401) {
        const errData = await resp.json().catch(() => ({}));
        const loginBase = errData.login_url || "/login/";
        window.location.href = `${loginBase}?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
        return;
      }
      if (!resp.ok) throw new Error("Search request failed");
      const data = await resp.json();
      if (!data.ok) throw new Error("Unexpected response");

      currentPins = Array.isArray(data.map_pins) ? data.map_pins : [];

      if (data.total_count === 0) {
        resultsWrap.innerHTML = `
          <div class="state-box">
            <h2 class="card-title" style="margin-bottom: 0.4rem;">No surplus found within 20 km</h2>
            <p class="label-muted" style="margin: 0;">Try adjusting your keyword, category, or pickup area.</p>
          </div>`;
      } else {
        resultsWrap.innerHTML = `<div class="listings-grid" id="listings-grid">${data.cards_html}</div>`;
      }
      if (window.__buildBackRefreshCalcOptions && Array.isArray(data.results)) {
        window.__buildBackRefreshCalcOptions(data.results);
      }

      const plural = data.total_count === 1 ? "" : "s";
      countLabel.innerHTML = `<strong style="color: var(--text);">${data.total_count}</strong> listing${plural} within 20 km`;

      if (data.buyer_location && data.buyer_location.address) {
        activeLocLabel.textContent = data.buyer_location.address;
      }

      updatePagination(data);
      if (mapPanel && !mapPanel.hidden) {
        renderMapPins();
      }

      const urlParams = buildParams(data.page);
      window.history.replaceState({}, "", `${window.location.pathname}?${urlParams.toString()}`);
    } catch (_err) {
      errorBox.hidden = false;
    } finally {
      skeletons.hidden = true;
      resultsWrap.style.opacity = "1";
    }
  }

  function updatePagination(data) {
    if (!paginationNav) return;
    if (data.num_pages <= 1) {
      paginationNav.hidden = true;
      paginationNav.dataset.wasHidden = "1";
      return;
    }
    paginationNav.dataset.wasHidden = "0";
    paginationNav.hidden = mapPanel && !mapPanel.hidden;
    const buttons = paginationNav.querySelectorAll("button[data-page]");
    const prevBtn = buttons[0];
    const nextBtn = buttons[1];
    const status = document.getElementById("pagination-status");

    prevBtn.dataset.page = String(data.page - 1);
    prevBtn.disabled = !data.has_previous;
    nextBtn.dataset.page = String(data.page + 1);
    nextBtn.disabled = !data.has_next;
    status.textContent = `Page ${data.page} of ${data.num_pages}`;
  }

  function scheduleFetch() {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => fetchListings(1), 300);
  }

  catChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      catChips.forEach((c) => c.classList.remove("is-active"));
      chip.classList.add("is-active");
      catInput.value = chip.dataset.category || "";
      fetchListings(1);
    });
  });

  qInput.addEventListener("input", scheduleFetch);
  sortSelect.addEventListener("change", () => fetchListings(1));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    fetchListings(1);
  });

  if (retryBtn) retryBtn.addEventListener("click", () => fetchListings(currentPage));

  if (paginationNav) {
    paginationNav.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-page]");
      if (!btn || btn.disabled) return;
      fetchListings(parseInt(btn.dataset.page, 10) || 1);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  if (gpsBtn && window.BuildBackMaps) {
    gpsBtn.addEventListener("click", async () => {
      const prev = gpsBtn.textContent;
      gpsBtn.disabled = true;
      gpsBtn.textContent = "Locating...";
      try {
        const coords = await window.BuildBackMaps.requestBrowserGps();
        latInput.value = coords.lat.toFixed(6);
        lngInput.value = coords.lng.toFixed(6);
        addrInput.value = "My Current GPS Location";
        if (addressSearch) addressSearch.value = addrInput.value;
        if (manualLat) manualLat.value = coords.lat.toFixed(4);
        if (manualLng) manualLng.value = coords.lng.toFixed(4);
        fetchListings(1);
      } catch (err) {
        window.alert(err.message + " Use the address box or Coords button instead.");
      } finally {
        gpsBtn.disabled = false;
        gpsBtn.textContent = prev;
      }
    });
  }

  if (toggleCoordsBtn && coordsBox) {
    toggleCoordsBtn.addEventListener("click", () => {
      coordsBox.hidden = !coordsBox.hidden;
    });
  }

  if (applyCoordsBtn) {
    applyCoordsBtn.addEventListener("click", () => {
      const lat = parseFloat(manualLat.value);
      const lng = parseFloat(manualLng.value);
      if (Number.isNaN(lat) || Number.isNaN(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
        window.alert("Enter valid latitude (-90..90) and longitude (-180..180).");
        return;
      }
      latInput.value = lat.toFixed(6);
      lngInput.value = lng.toFixed(6);
      addrInput.value = `Coordinates (${lat.toFixed(3)}, ${lng.toFixed(3)})`;
      if (addressSearch) addressSearch.value = addrInput.value;
      fetchListings(1);
    });
  }

  if (window.BuildBackMaps && addressSearch) {
    window.BuildBackMaps.initBrowseAutocomplete(addressSearch, (place) => {
      latInput.value = place.lat.toFixed(6);
      lngInput.value = place.lng.toFixed(6);
      addrInput.value = place.address;
      if (manualLat) manualLat.value = place.lat.toFixed(4);
      if (manualLng) manualLng.value = place.lng.toFixed(4);
      fetchListings(1);
    });
  }

  // Inline Browse Transport & Savings Calculator
  const calcPanel = document.getElementById("browse-calculator-panel");
  const calcForm = document.getElementById("browse-calculator-form");
  const calcSelect = document.getElementById("browse-calc-listing");
  const calcQty = document.getElementById("browse-calc-qty");
  const calcUnit = document.getElementById("browse-calc-unit");
  const calcVehicle = document.getElementById("browse-calc-vehicle");
  const calcRate = document.getElementById("browse-calc-rate");
  const calcMinFare = document.getElementById("browse-calc-min-fare");
  const calcNewUnit = document.getElementById("browse-calc-new-unit");
  const calcEmpty = document.getElementById("browse-calc-empty");
  const calcLoading = document.getElementById("browse-calc-loading");
  const calcErr = document.getElementById("browse-calc-error");
  const calcRes = document.getElementById("browse-calc-result");

  let resultsData = [];
  let vehicleDefaults = {};
  try {
    resultsData = JSON.parse(document.getElementById("browse-results-data").textContent || "[]");
  } catch (_e) {}
  try {
    vehicleDefaults = JSON.parse(document.getElementById("browse-vehicle-defaults").textContent || "{}");
  } catch (_e) {}

  function syncSelectedMaterial(matId) {
    const chosen = resultsData.find((item) => String(item.id) === String(matId)) || resultsData[0];
    if (!chosen || !calcSelect) return;
    calcSelect.value = String(chosen.id);
    if (calcQty) {
      calcQty.value = String(chosen.quantity);
      calcQty.max = String(chosen.quantity);
    }
    if (calcUnit) calcUnit.textContent = chosen.unit || "units";
    if (calcNewUnit) {
      calcNewUnit.value = "";
      calcNewUnit.placeholder = `Default: ₹${chosen.unit_original_price || ""}`;
    }
    if (calcEmpty) calcEmpty.hidden = false;
    if (calcRes) calcRes.hidden = true;
    if (calcErr) calcErr.hidden = true;
  }

  function refreshCalcSelectOptions(nextResults) {
    resultsData = Array.isArray(nextResults) ? nextResults : [];
    if (!calcPanel || !calcSelect) return;
    calcPanel.hidden = resultsData.length === 0;
    calcSelect.innerHTML = "";
    resultsData.forEach((item) => {
      const opt = document.createElement("option");
      opt.value = String(item.id);
      opt.textContent = `${item.name} — ₹${Math.round(item.price)} (${item.quantity} ${item.unit})`;
      calcSelect.appendChild(opt);
    });
    if (resultsData.length > 0) syncSelectedMaterial(resultsData[0].id);
  }

  if (resultsData.length > 0) syncSelectedMaterial(resultsData[0].id);

  if (calcSelect) {
    calcSelect.addEventListener("change", () => syncSelectedMaterial(calcSelect.value));
  }
  if (calcVehicle) {
    calcVehicle.addEventListener("change", () => {
      const info = vehicleDefaults[calcVehicle.value];
      if (info) {
        if (calcRate) calcRate.value = info.per_km_rate;
        if (calcMinFare) calcMinFare.value = info.min_fare;
      }
    });
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".js-browse-calc-btn");
    if (!btn) return;
    syncSelectedMaterial(btn.dataset.matId);
    if (calcPanel) calcPanel.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  if (calcForm) {
    const origFetch = window.fetch;
    calcForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (calcErr) calcErr.hidden = true;
      if (calcEmpty) calcEmpty.hidden = true;
      if (calcRes) calcRes.hidden = true;
      if (calcLoading) calcLoading.hidden = false;
      const csrf = calcForm.querySelector("[name=csrfmiddlewaretoken]")?.value || "";
      try {
        const resp = await origFetch(calcForm.dataset.calcEndpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: JSON.stringify({
            material_id: calcSelect.value,
            quantity_needed: Number(calcQty.value),
            vehicle: calcVehicle.value,
            per_km_rate: Number(calcRate.value),
            min_fare: Number(calcMinFare.value),
            new_price_per_unit: calcNewUnit.value ? Number(calcNewUnit.value) : undefined,
            buyer_lat: Number(latInput.value),
            buyer_lng: Number(lngInput.value),
          }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) throw new Error(data.error || "Estimate failed.");
        const est = data.estimate;
        document.getElementById("browse-res-verdict").textContent = est.verdict;
        document.getElementById("browse-res-verdict").className =
          `verdict-pill ${est.is_worth_buying ? "verdict-pill--worth" : "verdict-pill--not"}`;
        document.getElementById("browse-res-total").textContent = `₹${est.total_cost}`;
        document.getElementById("browse-res-savings").textContent = `₹${est.savings_amount} (${est.savings_percent}%)`;
        document.getElementById("browse-res-distance").textContent = `${est.road_distance_km} km`;
        document.getElementById("browse-res-material").textContent = `₹${est.material_cost}`;
        document.getElementById("browse-res-transport").textContent = `₹${est.transport_cost}`;
        document.getElementById("browse-res-new-total").textContent = `₹${est.new_total_cost}`;
        if (calcRes) calcRes.hidden = false;
      } catch (err) {
        if (calcErr) {
          calcErr.textContent = err.message || "Unable to calculate right now.";
          calcErr.hidden = false;
        }
      } finally {
        if (calcLoading) calcLoading.hidden = true;
      }
    });
  }

  window.__buildBackRefreshCalcOptions = refreshCalcSelectOptions;
})();
