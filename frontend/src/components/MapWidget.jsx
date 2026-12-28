"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

const SAGE_MAP_STYLES = [
  { elementType: "geometry", stylers: [{ color: "#eaede4" }] },
  { elementType: "labels.text.fill", stylers: [{ color: "#5e655b" }] },
  { elementType: "labels.text.stroke", stylers: [{ color: "#f6f7f2" }] },
  { featureType: "road", elementType: "geometry", stylers: [{ color: "#ffffff" }] },
  { featureType: "road.arterial", elementType: "geometry", stylers: [{ color: "#fbf3e2" }] },
  { featureType: "water", elementType: "geometry", stylers: [{ color: "#c8d7d9" }] },
];

let loadPromise = null;
function loadGoogleMaps(apiKey) {
  if (typeof window === "undefined") return Promise.reject(new Error("SSR"));
  if (window.google && window.google.maps) return Promise.resolve(window.google.maps);
  if (!apiKey) return Promise.reject(new Error("Google Maps API key not configured"));
  if (loadPromise) return loadPromise;

  loadPromise = new Promise((resolve, reject) => {
    window.__buildBackNextMapsReady = () => resolve(window.google.maps);
    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&libraries=places&callback=__buildBackNextMapsReady`;
    script.async = true;
    script.defer = true;
    script.onerror = () => {
      loadPromise = null;
      reject(new Error("Failed to load Google Maps"));
    };
    document.head.appendChild(script);
  });
  return loadPromise;
}

export function requestBrowserGps() {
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

export default function MapWidget({
  apiKey = "",
  lat = 12.9716,
  lng = 77.5946,
  pins = [],
  draggable = false,
  onPickCoords = null,
  currency = "₹",
  tall = false,
}) {
  const router = useRouter();
  const containerRef = useRef(null);
  const onPickCoordsRef = useRef(onPickCoords);
  const routerRef = useRef(router);
  const [fallback, setFallback] = useState(!apiKey);

  useEffect(() => {
    onPickCoordsRef.current = onPickCoords;
  }, [onPickCoords]);

  useEffect(() => {
    routerRef.current = router;
  }, [router]);

  const pinsKey = JSON.stringify(pins);
  const parsedLat = Number(lat);
  const parsedLng = Number(lng);
  const safeLat = String(lat ?? "").trim() !== "" && Number.isFinite(parsedLat) ? parsedLat : 12.9716;
  const safeLng = String(lng ?? "").trim() !== "" && Number.isFinite(parsedLng) ? parsedLng : 77.5946;

  useEffect(() => {
    let cancelled = false;
    const parsedPins = JSON.parse(pinsKey);
    const prevAuthFailure = window.gm_authFailure;
    window.gm_authFailure = () => {
      loadPromise = null;
      if (!cancelled) setFallback(true);
    };

    loadGoogleMaps(apiKey)
      .then((maps) => {
        if (cancelled || !containerRef.current) return;
        setFallback(false);
        const center = { lat: safeLat, lng: safeLng };
        const map = new maps.Map(containerRef.current, {
          center,
          zoom: parsedPins.length > 1 ? 12 : 14,
          styles: SAGE_MAP_STYLES,
          mapTypeControl: false,
          streetViewControl: false,
        });

        if (draggable) {
          const geocoder = new maps.Geocoder();
          const marker = new maps.Marker({ position: center, map, draggable: true });
          marker.addListener("dragend", () => {
            const p = marker.getPosition();
            geocoder.geocode({ location: p }, (results, status) => {
              const addr = status === "OK" && results?.[0] ? results[0].formatted_address : undefined;
              onPickCoordsRef.current?.(p.lat(), p.lng(), addr);
            });
          });
          map.addListener("click", (e) => {
            marker.setPosition(e.latLng);
            onPickCoordsRef.current?.(e.latLng.lat(), e.latLng.lng());
          });
        } else if (parsedPins.length === 0) {
          new maps.Marker({ position: center, map });
        } else {
          parsedPins.forEach((pin) => {
            const marker = new maps.Marker({
              position: { lat: Number(pin.lat), lng: Number(pin.lng) },
              map,
              title: `${pin.title} (${currency}${Math.round(pin.price)})`,
            });
            marker.addListener("click", () => {
              if (pin.url) routerRef.current.push(pin.url);
            });
          });
        }
      })
      .catch(() => {
        if (!cancelled) setFallback(true);
      });

    return () => {
      cancelled = true;
      window.gm_authFailure = prevAuthFailure;
    };
  }, [apiKey, safeLat, safeLng, pinsKey, draggable, currency]);

  return (
    <div className="map-shell">
      <div
        ref={containerRef}
        className={`map-canvas ${tall ? "map-canvas--tall" : ""}`}
        style={{ display: fallback ? "none" : "block" }}
      />
      {fallback ? (
        <div className={`map-canvas ${tall ? "map-canvas--tall" : ""}`}>
          <div>
            <p style={{ margin: "0 0 0.3rem", fontWeight: 500 }}>
              Location Pin: {safeLat.toFixed(4)}, {safeLng.toFixed(4)}
            </p>
            <p className="label-muted" style={{ margin: "0 0 0.75rem" }}>
              Configure GOOGLE_MAPS_API_KEY in your backend environment for interactive Google Map tiles.
            </p>
            {pins.length > 0 ? (
              <div className="map-fallback-pins">
                {pins.slice(0, 8).map((pin) => (
                  <Link key={pin.id} href={pin.url || `/materials/${pin.id}`} className="price-chip-pin">
                    {currency}
                    {Math.round(pin.price)} &middot; {(pin.title || "Listing").slice(0, 20)}
                  </Link>
                ))}
              </div>
            ) : (
              <a
                className="btn btn-secondary btn-sm"
                target="_blank"
                rel="noopener noreferrer"
                href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(safeLat)},${encodeURIComponent(safeLng)}`}
              >
                Open in Google Maps &rarr;
              </a>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
