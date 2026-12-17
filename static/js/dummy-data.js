(function () {
  "use strict";

  // Reference data contract & offline fallback defaults (no stock photos).
  const VEHICLE_DEFAULTS = {
    bike: { label: "Bike / Two-Wheeler", per_km_rate: 12, min_fare: 60 },
    auto: { label: "Auto / Three-Wheeler", per_km_rate: 20, min_fare: 150 },
    "mini-truck": { label: "Mini-Truck", per_km_rate: 35, min_fare: 400 },
  };

  const SAMPLE_LISTINGS = [
    {
      id: 1,
      name: "Kajaria Matte Porcelain Tiles 2x2 ft",
      category: "tiles",
      price: 4800,
      original_price: 9600,
      quantity: 120,
      unit: "sq.ft",
      condition: "Unused",
      distance_km: 3.4,
      image_urls: [],
      seller_name: "Arjun Studio Builds",
      seller_phone: "+91 98450 11223",
      status: "available",
      lat: 12.9784,
      lng: 77.6408,
    },
    {
      id: 2,
      name: "UltraTech OPC 53 Grade Cement",
      category: "cement",
      price: 5400,
      original_price: 7560,
      quantity: 18,
      unit: "bags",
      condition: "Unused",
      distance_km: 5.2,
      image_urls: [],
      seller_name: "Arjun Studio Builds",
      seller_phone: "+91 98450 11223",
      status: "available",
      lat: 12.9352,
      lng: 77.6245,
    },
  ];

  window.BUILDBACK_DUMMY_DATA = {
    VEHICLE_DEFAULTS,
    SAMPLE_LISTINGS,
  };
})();
