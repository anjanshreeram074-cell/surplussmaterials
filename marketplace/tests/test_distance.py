from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from django.utils import timezone

from marketplace.models import DistanceCache
from marketplace.services.distance import bounding_box, get_road_distance, haversine_km


class DistanceServiceTests(TestCase):
    def test_haversine_and_bounding_box(self):
        # Bengaluru MG Road to Indiranagar (~4.2 km)
        dist = haversine_km(12.9756, 77.6066, 12.9784, 77.6408)
        self.assertGreater(dist, 3.0)
        self.assertLess(dist, 5.0)

        min_lat, max_lat, min_lng, max_lng = bounding_box(12.9756, 77.6066, 20.0)
        self.assertTrue(min_lat < 12.9756 < max_lat)
        self.assertTrue(min_lng < 77.6066 < max_lng)

    @override_settings(GOOGLE_MAPS_SERVER_API_KEY="test-key")
    @patch("marketplace.services.distance.requests.get")
    def test_distance_matrix_fetches_and_caches_for_7_days(self, mock_get):
        mock_resp = Mock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "status": "OK",
            "rows": [
                {
                    "elements": [
                        {
                            "status": "OK",
                            "distance": {"value": 6400},
                            "duration": {"value": 1080},
                        }
                    ]
                }
            ],
        }
        mock_get.return_value = mock_resp

        first = get_road_distance(12.97161, 77.59461, 12.93521, 77.62451)
        self.assertEqual(first.km, 6.4)
        self.assertEqual(first.minutes, 18)
        self.assertEqual(first.source, "distance_matrix")
        self.assertEqual(DistanceCache.objects.count(), 1)
        self.assertEqual(mock_get.call_count, 1)

        # Second call with coordinates rounding to the same 4 decimals hits DB cache.
        second = get_road_distance(12.97162, 77.59462, 12.93522, 77.62452)
        self.assertEqual(second.km, 6.4)
        self.assertEqual(second.source, "cache")
        self.assertEqual(mock_get.call_count, 1)

    @override_settings(GOOGLE_MAPS_SERVER_API_KEY="")
    def test_expired_cache_and_missing_key_uses_haversine_fallback(self):
        DistanceCache.objects.create(
            origin_lat=Decimal("12.9716"),
            origin_lng=Decimal("77.5946"),
            dest_lat=Decimal("12.9352"),
            dest_lng=Decimal("77.6245"),
            km=Decimal("99.00"),
            minutes=99,
            expires_at=timezone.now() - timedelta(hours=1),
        )
        result = get_road_distance(12.9716, 77.5946, 12.9352, 77.6245)
        self.assertEqual(result.source, "haversine_fallback")
        self.assertGreater(result.km, 4.0)
        self.assertLess(result.km, 10.0)
