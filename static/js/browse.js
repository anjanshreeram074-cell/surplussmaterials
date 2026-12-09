(function () {
  "use strict";

  const form = document.getElementById("browse-filter-form");
  if (!form) return;

  const qInput = document.getElementById("filter-q");
  const catSelect = document.getElementById("filter-category");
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

  let currentPage = 1;
  let debounceTimer = null;

  function buildParams(page) {
    const params = new URLSearchParams();
    if (qInput.value.trim()) params.set("q", qInput.value.trim());
    if (catSelect.value) params.set("category", catSelect.value);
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
      if (!resp.ok) throw new Error("Search request failed");
      const data = await resp.json();
      if (!data.ok) throw new Error("Unexpected response");

      if (data.total_count === 0) {
        resultsWrap.innerHTML = `
          <div class="state-box">
            <h2 style="font-family: var(--font-display); margin-top: 0;">No surplus found within 20 km</h2>
            <p class="section-lead" style="margin-inline: auto;">Try adjusting your keyword, category, or pickup area.</p>
          </div>`;
      } else {
        resultsWrap.innerHTML = `<div class="listings-grid" id="listings-grid">${data.cards_html}</div>`;
      }

      const plural = data.total_count === 1 ? "" : "s";
      countLabel.textContent = `${data.total_count} listing${plural} found`;

      if (data.buyer_location && data.buyer_location.address) {
        activeLocLabel.textContent = data.buyer_location.address;
      }

      updatePagination(data);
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
      return;
    }
    paginationNav.hidden = false;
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

  qInput.addEventListener("input", scheduleFetch);
  catSelect.addEventListener("change", () => fetchListings(1));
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
})();
