(function () {
  "use strict";

  const DARK_MAP_STYLES = [
    { elementType: "geometry", stylers: [{ color: "#151a22" }] },
    { elementType: "labels.text.stroke", stylers: [{ color: "#0d1016" }] },
    { elementType: "labels.text.fill", stylers: [{ color: "#8b8f98" }] },
    { featureType: "road", elementType: "geometry", stylers: [{ color: "#232a36" }] },
    { featureType: "water", elementType: "geometry", stylers: [{ color: "#090b10" }] },
  ];

  let mapsLoadPromise = null;

  function loadGoogleMaps(apiKey) {
    if (window.google && window.google.maps) {
      return Promise.resolve(window.google.maps);
    }
    if (!apiKey) {
      return Promise.reject(new Error("Google Maps key not configured"));
    }
    if (mapsLoadPromise) return mapsLoadPromise;

    mapsLoadPromise = new Promise((resolve, reject) => {
      window.__buildBackMapsReady = () => resolve(window.google.maps);
      const script = document.createElement("script");
      script.src =
        "https://maps.googleapis.com/maps/api/js?key=" +
        encodeURIComponent(apiKey) +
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

    loadGoogleMaps(window.BUILDBACK_MAPS_KEY)
      .then((maps) => {
        const center = { lat: startLat, lng: startLng };
        mapInstance = new maps.Map(mapEl, {
          center,
          zoom: 14,
          styles: DARK_MAP_STYLES,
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
        mapEl.innerHTML =
          "<div><p style='margin:0 0 .35rem;color:var(--text)'>Map preview needs a Google Maps API key.</p>" +
          "<p class='field-hint' style='margin:0'>Use GPS Location or adjust the Latitude/Longitude fields below.</p></div>";
      });
  }

  function initBrowseAutocomplete(inputEl, onSelect) {
    if (!inputEl) return;
    loadGoogleMaps(window.BUILDBACK_MAPS_KEY)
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
    loadGoogleMaps(window.BUILDBACK_MAPS_KEY)
      .then((maps) => {
        const pos = { lat: Number(lat), lng: Number(lng) };
        const map = new maps.Map(mapEl, {
          center: pos,
          zoom: 14,
          styles: DARK_MAP_STYLES,
          mapTypeControl: false,
          streetViewControl: false,
        });
        new maps.Marker({ position: pos, map, title: title || "Pickup location" });
      })
      .catch(() => {
        mapEl.innerHTML =
          `<div><p style='margin:0 0 .35rem;color:var(--text)'>Pickup Pin: ${Number(lat).toFixed(4)}, ${Number(lng).toFixed(4)}</p>` +
          `<a class='text-gold' target='_blank' rel='noopener noreferrer' href='https://www.google.com/maps/search/?api=1&query=${lat},${lng}'>Open in Google Maps &rarr;</a></div>`;
      });
  }

  window.BuildBackMaps = {
    requestBrowserGps,
    initSellMap,
    initBrowseAutocomplete,
    initDetailMap,
  };
})();
