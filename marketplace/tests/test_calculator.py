from decimal import Decimal

from django.test import SimpleTestCase

from marketplace.services.calculator import VEHICLE_DEFAULTS, calculate_estimate


class CalculatorServiceTests(SimpleTestCase):
    def test_worth_buying_with_vehicle_defaults_and_min_fare(self):
        # 50 sq.ft tiles selling at 2000 (40/sq.ft), originally 5000 (100/sq.ft)
        # Need 25 sq.ft -> material = 1000; bike 3 km * 12 = 36 < min_fare 60 -> transport = 60
        # Total = 1060 vs new = 2500 -> savings = 1440 (57.6%)
        result = calculate_estimate(
            quantity_needed=25,
            available_quantity=50,
            listing_selling_price=2000,
            listing_original_price=5000,
            road_distance_km=3,
            vehicle="bike",
        )
        self.assertEqual(result.material_cost, Decimal("1000.00"))
        self.assertEqual(result.transport_cost, VEHICLE_DEFAULTS["bike"]["min_fare"])
        self.assertEqual(result.total_cost, Decimal("1060.00"))
        self.assertEqual(result.new_total_cost, Decimal("2500.00"))
        self.assertEqual(result.savings_amount, Decimal("1440.00"))
        self.assertEqual(result.savings_percent, Decimal("57.6"))
        self.assertEqual(result.verdict, "Worth buying")
        self.assertTrue(result.is_worth_buying)

    def test_not_worth_it_when_transport_exceeds_discount(self):
        # 10 bags selling at 3400 (340/bag), originally 3600 (360/bag)
        # Mini-truck 18 km * 35 = 630 (> min_fare 400) -> total = 4030 > new = 3600
        result = calculate_estimate(
            quantity_needed=10,
            available_quantity=10,
            listing_selling_price=3400,
            listing_original_price=3600,
            road_distance_km=18,
            vehicle="mini-truck",
        )
        self.assertEqual(result.transport_cost, Decimal("630.00"))
        self.assertEqual(result.total_cost, Decimal("4030.00"))
        self.assertEqual(result.savings_amount, Decimal("-430.00"))
        self.assertEqual(result.verdict, "Not worth it")
        self.assertFalse(result.is_worth_buying)

    def test_custom_rate_min_fare_and_new_unit_price_override(self):
        result = calculate_estimate(
            quantity_needed=5,
            available_quantity=10,
            listing_selling_price=2000,
            listing_original_price=3000,
            road_distance_km=10,
            vehicle="auto",
            per_km_rate=25,
            min_fare=100,
            new_unit_price=400,
        )
        # material = 1000, transport = 250, total = 1250, new = 2000 -> savings = 750 (37.5%)
        self.assertEqual(result.transport_cost, Decimal("250.00"))
        self.assertEqual(result.new_total_cost, Decimal("2000.00"))
        self.assertEqual(result.savings_amount, Decimal("750.00"))
        self.assertEqual(result.savings_percent, Decimal("37.5"))
        self.assertEqual(result.verdict, "Worth buying")

    def test_validation_rejects_excess_quantity_or_bad_vehicle(self):
        with self.assertRaises(ValueError):
            calculate_estimate(
                quantity_needed=15,
                available_quantity=10,
                listing_selling_price=1000,
                listing_original_price=1500,
                road_distance_km=5,
                vehicle="auto",
            )
        with self.assertRaises(ValueError):
            calculate_estimate(
                quantity_needed=5,
                available_quantity=10,
                listing_selling_price=1000,
                listing_original_price=1500,
                road_distance_km=5,
                vehicle="helicopter",
            )
