"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

const AuthContext = createContext(null);
const ENV_MAPS_KEY = process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY || "";

function mergeServerConfig(prev, incoming) {
  return {
    ...prev,
    ...incoming,
    google_maps_api_key: incoming?.google_maps_api_key || ENV_MAPS_KEY || prev.google_maps_api_key || "",
  };
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [counts, setCounts] = useState({ browse: 0, my_listings: 0 });
  const [config, setConfig] = useState({
    currency_symbol: "₹",
    search_radius_km: 20,
    google_maps_api_key: ENV_MAPS_KEY,
    default_location: { lat: 12.9716, lng: 77.5946, address: "Bengaluru, Karnataka" },
    contact_email: "hello@buildback.local",
    contact_phone: "+91 98765 43210",
    contact_address: "Bengaluru, India",
  });
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const res = await apiFetch("/api/auth/me/");
      if (res.data?.config) {
        setConfig((prev) => mergeServerConfig(prev, res.data.config));
      }
      if (res.ok && res.data.user) {
        setUser(res.data.user);
        setCounts(res.data.counts || { browse: 0, my_listings: 0 });
      } else {
        setUser(null);
        setCounts({ browse: 0, my_listings: 0 });
      }
    } catch (_err) {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch("/api/auth/me/")
      .then((res) => {
        if (!active) return;
        if (res.data?.config) {
          setConfig((prev) => mergeServerConfig(prev, res.data.config));
        }
        if (res.ok && res.data.user) {
          setUser(res.data.user);
          setCounts(res.data.counts || { browse: 0, my_listings: 0 });
        } else {
          setUser(null);
          setCounts({ browse: 0, my_listings: 0 });
        }
      })
      .catch(() => {
        if (active) setUser(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <AuthContext.Provider value={{ user, setUser, counts, setCounts, config, loading, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
