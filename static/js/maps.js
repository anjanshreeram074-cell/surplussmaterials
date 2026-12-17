(function () {
  "use strict";

  const SAGE_CREAM_MAP_STYLES = [
    { elementType: "geometry", stylers: [{ color: "#eaede4" }] },
    { elementType: "labels.text.fill", stylers: [{ color: "#5e655b" }] },
    { elementType: "labels.text.stroke", stylers: [{ color: "#f6f7f2" }] },
    { featureType: "poi", elementType: "geometry", stylers: [{ color: "#dfe4d6" }] },
    { featureType: "road", elementType: "geometry", stylers: [{ color: "#ffffff" }] },
    { featureType: "road.arterial", elementType: "geometry", stylers: [{ color: "#fbf3e2" }] },
    { featureType: "water", elementType: "geometry", stylers: [{ color: "#c8d7d9" }] },
  ];

  let mapsLoadPromise = null;

  function getApiKey() {
    return window.BUILDBACK_MAPS_KEY || (document.body && document.body.dataset ? document.body.dataset.mapsKey : "") || "";
  }

  function getCurrency() {
    return (document.body && document.body.dataset && document.body.dataset.currency) || "₹";
  }

  function renderFallbackNotice(container, titleText, hintText, linkHref, linkLabel) {
    container.textContent = "";
    const wrap = document.createElement("div");
    const p1 = document.createElement("p");
    p1.style.margin = "0 0 .3rem";
    p1.style.fontWeight = "500";
    p1.style.color = "var(--text)";
    p1.textContent = titleText;
    wrap.appendChild(p1);
    if (hintText) {
      const p2 = document.createElement("p");
      p2.className = "label-muted";
      p2.style.margin = "0";
      p2.textContent = hintText;
      wrap.appendChild(p2);
    }
    if (linkHref && linkLabel) {
      const a = document.createElement("a");
      a.className = "btn btn-secondary btn-sm";
      a.style.marginTop = "0.65rem";
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.href = linkHref;
      a.textContent = linkLabel;
      wrap.appendChild(a);
    }
    container.appendChild(wrap);
    return wrap;
  }

  function loadGoogleMaps(apiKey) {
    const resolvedKey = apiKey || getApiKey();
    if (window.google && window.google.maps) {
      return Promise.resolve(window.google.maps);
    }
    if (!resolvedKey) {
      return Promise.reject(new Error("Google Maps key not configured"));
    }
    if (mapsLoadPromise) return mapsLoadPromise;

    mapsLoadPromise = new Promise((resolve, reject) => {
      window.__buildBackMapsReady = () => resolve(window.google.maps);
      const script = document.createElement("script");
      script.src =
        "https://maps.googleapis.com/maps/api/js?key=" +
        encodeURIComponent(resolvedKey) +
        "&libraries=places&callback=__buildBackMapsReady";
      script.async = true;
      script.defer = true;
      script.onerror = () => reject(new Error("Failed to load Google Maps script"));
      document.head.appendChild(script);
    });
    return mapsLoadPromise;
  }

  function requestBrowserGps() {
    return new Promise((resolve, reject) => {
      if (!navigator.geolocation) {
        reject(new Error("Geolocation is not supported by your browser."));
        return;
      }
      navigator.geolocation.getCurrentPosition(
        (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
        (err) => reject(new Error(err.message || "Could not get GPS position.")),
        { enableHighAccuracy: true, timeout: 8000 }
      );
    });
  }

  function createPriceChipOverlay(maps, map, pin) {
    class PriceChipOverlay extends maps.OverlayView {
      constructor() {
        super();
        this.div = null;
      }
      onAdd() {
        const div = document.createElement("a");
        div.className = "price-chip-pin";
        div.href = pin.url || "#";
        div.title = pin.title || "";
        div.style.position = "absolute";
        div.style.transform = "translate(-50%, -100%)";
        div.style.cursor = "pointer";
        div.textContent = `${getCurrency()}${Math.round(pin.price)}`;
        this.div = div;
        const panes = this.getPanes();
        if (panes && panes.overlayMouseTarget) {
          panes.overlayMouseTarget.appendChild(div);
        }
      }
      draw() {
        if (!this.div) return;
        const proj = this.getProjection();
        if (!proj) return;
        const point = proj.fromLatLngToDivPixel(new maps.LatLng(pin.lat, pin.lng));
        if (point) {
          this.div.style.left = `${point.x}px`;
          this.div.style.top = `${point.y}px`;
        }
      }
      onRemove() {
        if (this.div && this.div.parentNode) {
          this.div.parentNode.removeChild(this.div);
        }
        this.div = null;
      }
    }
    const overlay = new PriceChipOverlay();
    overlay.setMap(map);
    return overlay;
  }

  function renderPinsMap(mapEl, centerLat, centerLng, pins) {
    if (!mapEl) return;
    const safePins = Array.isArray(pins) ? pins : [];
    const currency = getCurrency();

    loadGoogleMaps()
      .then((maps) => {
        const center = { lat: Number(centerLat) || 12.9716, lng: Number(centerLng) || 77.5946 };
        const map = new maps.Map(mapEl, {
          center,
          zoom: 12,
          styles: SAGE_CREAM_MAP_STYLES,
          mapTypeControl: false,
          streetViewControl: false,
        });
        safePins.forEach((pin) => createPriceChipOverlay(maps, map, pin));
      })
      .catch(() => {
        const wrap = renderFallbackNotice(
          mapEl,
          `20 km radius around ${Number(centerLat).toFixed(3)}, ${Number(centerLng).toFixed(3)}`,
          safePins.length ? "Configure GOOGLE_MAPS_API_KEY in .env for interactive Google Map tiles." : "No pins in this area yet."
        );
        if (safePins.length) {
          const pinRow = document.createElement("div");
          pinRow.className = "map-fallback-pins";
          safePins.slice(0, 8).forEach((pin) => {
            const chip = document.createElement("a");
            chip.className = "price-chip-pin";
            chip.href = pin.url || "#";
            chip.textContent = `${currency}${Math.round(pin.price)} · ${pin.title.slice(0, 20)}`;
            pinRow.appendChild(chip);
          });
          wrap.appendChild(pinRow);
        }
      });
  }

  function initSellMap({ mapEl, addressInput, latInput, lngInput, latDisplay, lngDisplay, gpsBtn }) {
    const startLat = parseFloat(latInput.value) || 12.9716;
    const startLng = parseFloat(lngInput.value) || 77.5946;

    function syncCoords(lat, lng, address) {
      const fixedLat = Number(lat).toFixed(6);
      const fixedLng = Number(lng).toFixed(6);
      latInput.value = fixedLat;
      lngInput.value = fixedLng;
      if (latDisplay) latDisplay.value = fixedLat;
      if (lngDisplay) lngDisplay.value = fixedLng;
      if (address && addressInput) addressInput.value = address;
    }

    if (latDisplay) {
      latDisplay.addEventListener("change", () => {
        const val = parseFloat(latDisplay.value);
        if (!Number.isNaN(val)) latInput.value = val.toFixed(6);
      });
    }
    if (lngDisplay) {
      lngDisplay.addEventListener("change", () => {
        const val = parseFloat(lngDisplay.value);
        if (!Number.isNaN(val)) lngInput.value = val.toFixed(6);
      });
    }

    let mapInstance = null;
    let markerInstance = null;
    let geocoder = null;

    if (gpsBtn) {
      gpsBtn.addEventListener("click", async () => {
        const prev = gpsBtn.textContent;
        gpsBtn.disabled = true;
        gpsBtn.textContent = "Locating...";
        try {
          const coords = await requestBrowserGps();
          syncCoords(coords.lat, coords.lng);
          if (mapInstance && markerInstance) {
            const pos = { lat: coords.lat, lng: coords.lng };
            mapInstance.setCenter(pos);
            mapInstance.setZoom(15);
            markerInstance.setPosition(pos);
            if (geocoder) {
              geocoder.geocode({ location: pos }, (results, status) => {
                if (status === "OK" && results && results[0]) {
                  addressInput.value = results[0].formatted_address;
                }
              });
            }
          }
        } catch (err) {
          window.alert(err.message + " You can drag the map pin or enter coordinates below.");
        } finally {
          gpsBtn.disabled = false;
          gpsBtn.textContent = prev;
        }
      });
    }

    loadGoogleMaps()
      .then((maps) => {
        const center = { lat: startLat, lng: startLng };
        mapInstance = new maps.Map(mapEl, {
          center,
          zoom: 14,
          styles: SAGE_CREAM_MAP_STYLES,
          mapTypeControl: false,
          streetViewControl: false,
        });
        geocoder = new maps.Geocoder();
        markerInstance = new maps.Marker({
          position: center,
          map: mapInstance,
          draggable: true,
        });

        markerInstance.addListener("dragend", () => {
          const p = markerInstance.getPosition();
          syncCoords(p.lat(), p.lng());
          geocoder.geocode({ location: p }, (results, status) => {
            if (status === "OK" && results && results[0]) {
              addressInput.value = results[0].formatted_address;
            }
          });
        });

        mapInstance.addListener("click", (e) => {
          markerInstance.setPosition(e.latLng);
          syncCoords(e.latLng.lat(), e.latLng.lng());
        });

        if (addressInput && maps.places) {
          const autocomplete = new maps.places.Autocomplete(addressInput, {
            fields: ["geometry", "formatted_address"],
          });
          autocomplete.addListener("place_changed", () => {
            const place = autocomplete.getPlace();
            if (place.geometry && place.geometry.location) {
              const loc = place.geometry.location;
              mapInstance.setCenter(loc);
              mapInstance.setZoom(15);
              markerInstance.setPosition(loc);
              syncCoords(loc.lat(), loc.lng(), place.formatted_address || addressInput.value);
            }
          });
        }
      })
      .catch(() => {
        renderFallbackNotice(
          mapEl,
          "Map preview needs a Google Maps API key.",
          "Use GPS Location or adjust the Latitude/Longitude fields below."
        );
      });
  }

  function initBrowseAutocomplete(inputEl, onSelect) {
    if (!inputEl) return;
    loadGoogleMaps()
      .then((maps) => {
        if (!maps.places) return;
        const autocomplete = new maps.places.Autocomplete(inputEl, {
          fields: ["geometry", "formatted_address", "name"],
        });
        autocomplete.addListener("place_changed", () => {
          const place = autocomplete.getPlace();
          if (place.geometry && place.geometry.location) {
            onSelect({
              lat: place.geometry.location.lat(),
              lng: place.geometry.location.lng(),
              address: place.formatted_address || place.name || inputEl.value,
            });
          }
        });
      })
      .catch(() => {
        // Manual coordinate fallback remains active when Maps JS is unavailable.
      });
  }

  function initDetailMap(mapEl, lat, lng, title) {
    if (!mapEl) return;
    loadGoogleMaps()
      .then((maps) => {
        const pos = { lat: Number(lat), lng: Number(lng) };
        const map = new maps.Map(mapEl, {
          center: pos,
          zoom: 14,
          styles: SAGE_CREAM_MAP_STYLES,
          mapTypeControl: false,
          streetViewControl: false,
        });
        new maps.Marker({ position: pos, map, title: title || "Pickup location" });
      })
      .catch(() => {
        const safeLat = Number(lat);
        const safeLng = Number(lng);
        const mapsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(safeLat)},${encodeURIComponent(safeLng)}`;
        renderFallbackNotice(
          mapEl,
          `Pickup Pin: ${safeLat.toFixed(4)}, ${safeLng.toFixed(4)}`,
          "Open coordinates in Google Maps:",
          mapsUrl,
          "Open in Google Maps →"
        );
      });
  }

  // Auto-init Home overview map & isometric/map toggle
  const homeMapEl = document.getElementById("home-map");
  const homePinsEl = document.getElementById("home-map-pins");
  const homeToggleBtn = document.getElementById("home-map-toggle");
  const homeIsoStage = document.getElementById("home-iso-stage");
  const homeMapWrap = document.getElementById("home-map-wrap");

  if (homeMapEl) {
    let pins = [];
    if (homePinsEl) {
      try {
        pins = JSON.parse(homePinsEl.textContent);
      } catch (_e) {
        pins = [];
      }
    }
    if (homeToggleBtn && homeIsoStage && homeMapWrap) {
      let mapRendered = false;
      homeToggleBtn.addEventListener("click", () => {
        const showMap = homeMapWrap.hidden;
        homeMapWrap.hidden = !showMap;
        homeIsoStage.hidden = showMap;
        homeToggleBtn.textContent = showMap ? "Site diagram" : "Map pins";
        if (showMap && !mapRendered) {
          mapRendered = true;
          renderPinsMap(homeMapEl, homeMapEl.dataset.lat, homeMapEl.dataset.lng, pins);
        }
      });
    } else {
      renderPinsMap(homeMapEl, homeMapEl.dataset.lat, homeMapEl.dataset.lng, pins);
    }
  }

  window.BuildBackMaps = {
    requestBrowserGps,
    renderPinsMap,
    initSellMap,
    initBrowseAutocomplete,
    initDetailMap,
  };
})();
