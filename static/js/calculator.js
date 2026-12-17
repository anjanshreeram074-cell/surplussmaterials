(function () {
  "use strict";

  const mainImg = document.getElementById("detail-main-image");
  const thumbBtns = document.querySelectorAll(".gallery-thumb-btn");
  thumbBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      if (mainImg && btn.dataset.fullSrc) {
        mainImg.src = btn.dataset.fullSrc;
      }
      thumbBtns.forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
    });
  });

  const mapEl = document.getElementById("detail-map");
  if (mapEl && window.BuildBackMaps) {
    window.BuildBackMaps.initDetailMap(
      mapEl,
      mapEl.dataset.lat,
      mapEl.dataset.lng,
      mapEl.dataset.title
    );
  }

  const form = document.getElementById("calculator-form");
  if (!form) return;

  const materialIdInput = document.getElementById("calc-material-id");
  const availQty = parseFloat(document.getElementById("calc-available-qty").value) || 0;
  const buyerLatInput = document.getElementById("calc-buyer-lat");
  const buyerLngInput = document.getElementById("calc-buyer-lng");
  const qtyInput = document.getElementById("calc-qty");
  const vehicleSelect = document.getElementById("calc-vehicle");
  const rateInput = document.getElementById("calc-rate");
  const minFareInput = document.getElementById("calc-min-fare");
  const newUnitInput = document.getElementById("calc-new-unit");
  const validationErr = document.getElementById("calc-validation-error");
  const submitBtn = document.getElementById("calc-submit-btn");

  const emptyState = document.getElementById("calc-empty-state");
  const loadingState = document.getElementById("calc-loading-state");
  const errorState = document.getElementById("calc-error-state");
  const errorText = document.getElementById("calc-error-text");
  const retryBtn = document.getElementById("calc-retry-btn");
  const resultState = document.getElementById("calc-result-state");

  const defaultsEl = document.getElementById("vehicle-defaults-data");
  let defaults = {};
  if (defaultsEl) {
    try {
      defaults = JSON.parse(defaultsEl.textContent);
    } catch (_err) {
      defaults = {};
    }
  }
  const calcEndpoint = form.dataset.calcEndpoint || "/calculator/estimate/";
  const currency = window.BuildBack ? window.BuildBack.getCurrency() : "₹";

  function setPanelState(state) {
    emptyState.hidden = state !== "empty";
    loadingState.hidden = state !== "loading";
    errorState.hidden = state !== "error";
    resultState.hidden = state !== "result";
  }

  vehicleSelect.addEventListener("change", () => {
    const preset = defaults[vehicleSelect.value];
    if (preset) {
      rateInput.value = preset.per_km_rate;
      minFareInput.value = preset.min_fare;
    }
  });

  function validateInputs() {
    validationErr.hidden = true;
    const qty = parseFloat(qtyInput.value);
    const rate = parseFloat(rateInput.value);
    const fare = parseFloat(minFareInput.value);
    const newUnit = newUnitInput.value.trim();

    if (!(qty > 0)) {
      validationErr.textContent = "Quantity needed must be greater than zero.";
      validationErr.hidden = false;
      return false;
    }
    if (availQty > 0 && qty > availQty) {
      validationErr.textContent = `Quantity needed cannot exceed available stock (${availQty}).`;
      validationErr.hidden = false;
      return false;
    }
    if (Number.isNaN(rate) || rate < 0 || Number.isNaN(fare) || fare < 0) {
      validationErr.textContent = "Transport rate and minimum fare must be zero or positive.";
      validationErr.hidden = false;
      return false;
    }
    if (newUnit !== "" && !(parseFloat(newUnit) > 0)) {
      validationErr.textContent = "Optional new price per unit must be greater than zero.";
      validationErr.hidden = false;
      return false;
    }
    return true;
  }

  function formatMoney(num) {
    return currency + Number(num).toLocaleString("en-IN", { maximumFractionDigits: 2 });
  }

  async function runEstimate() {
    if (!validateInputs()) return;

    setPanelState("loading");
    submitBtn.disabled = true;

    const payload = {
      material_id: materialIdInput.value,
      quantity_needed: qtyInput.value,
      vehicle: vehicleSelect.value,
      per_km_rate: rateInput.value,
      min_fare: minFareInput.value,
      new_unit_price: newUnitInput.value.trim() || null,
      buyer_lat: buyerLatInput.value,
      buyer_lng: buyerLngInput.value,
    };

    try {
      const resp = await fetch(calcEndpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": window.BuildBack ? window.BuildBack.getCsrfToken() : "",
        },
        body: JSON.stringify(payload),
      });
      if (resp.status === 401) {
        const errData = await resp.json().catch(() => ({}));
        const loginBase = errData.login_url || "/login/";
        window.location.href = `${loginBase}?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
        return;
      }
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        throw new Error(data.error || "Estimate failed.");
      }

      const est = data.estimate;
      document.getElementById("res-distance").textContent = `${est.road_distance_km} km (~${data.duration_minutes} min)`;
      document.getElementById("res-material").textContent = formatMoney(est.material_cost);
      document.getElementById("res-transport").textContent = formatMoney(est.transport_cost);
      document.getElementById("res-total").textContent = formatMoney(est.total_cost);
      document.getElementById("res-new-total").textContent = formatMoney(est.new_total_cost);

      const sign = est.savings_amount >= 0 ? "" : "-";
      document.getElementById("res-savings").textContent = `${sign}${formatMoney(Math.abs(est.savings_amount))} (${est.savings_percent}%)`;

      const verdictEl = document.getElementById("res-verdict");
      verdictEl.textContent = est.verdict;
      verdictEl.className = "verdict-pill " + (est.is_worth_buying ? "verdict-pill--worth" : "verdict-pill--not");

      const distDisplay = document.getElementById("detail-distance-display");
      if (distDisplay) {
        distDisplay.textContent = `${est.road_distance_km} km (~${data.duration_minutes} min)`;
      }

      setPanelState("result");
    } catch (err) {
      errorText.textContent = err.message || "Unable to compute transport estimate.";
      setPanelState("error");
    } finally {
      submitBtn.disabled = false;
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    runEstimate();
  });

  if (retryBtn) {
    retryBtn.addEventListener("click", runEstimate);
  }

  const gpsBtn = document.getElementById("detail-gps-btn");
  if (gpsBtn && window.BuildBackMaps) {
    gpsBtn.addEventListener("click", async () => {
      const prev = gpsBtn.textContent;
      gpsBtn.disabled = true;
      gpsBtn.textContent = "Locating...";
      try {
        const coords = await window.BuildBackMaps.requestBrowserGps();
        buyerLatInput.value = coords.lat.toFixed(6);
        buyerLngInput.value = coords.lng.toFixed(6);
        runEstimate();
      } catch (err) {
        window.alert(err.message);
      } finally {
        gpsBtn.disabled = false;
        gpsBtn.textContent = prev;
      }
    });
  }
})();
