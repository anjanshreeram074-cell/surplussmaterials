import io
import json
import re
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from marketplace.models import Location, Material, User
from marketplace.services.distance import RoadDistance


def make_png_upload(name="tile.png"):
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), (140, 170, 90)).save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


class NextJsApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.seller = User.objects.create_user(
            email="apiseller@buildback.test",
            name="API Seller",
            phone="+91 9876543210",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
        )
        self.buyer = User.objects.create_user(
            email="apibuyer@buildback.test",
            name="API Buyer",
            phone="+91 9876543211",
            password="StrongPass#2026",
            role=User.ROLE_BUYER,
        )
        self.mat = Material.objects.create(
            seller=self.seller,
            name="API Porcelain Tiles",
            category=Material.CATEGORY_TILES,
            quantity=Decimal("40.00"),
            unit="sq.ft",
            original_price=Decimal("4000.00"),
            selling_price=Decimal("2000.00"),
            condition=Material.CONDITION_UNUSED,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=self.mat.id,
            lat=Decimal("12.978400"),
            lng=Decimal("77.640800"),
            address="Indiranagar, Bengaluru",
        )

    def test_unauthenticated_api_endpoints_return_401(self):
        for url in [
            reverse("api_me"),
            reverse("api_dashboard"),
            reverse("api_materials"),
            reverse("api_material_detail", args=[self.mat.id]),
            reverse("api_my_listings"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 401, f"Expected 401 for {url}")

        calc_resp = self.client.post(
            reverse("api_calculator_estimate"),
            data=json.dumps({"material_id": self.mat.id, "quantity_needed": 1}),
            content_type="application/json",
        )
        self.assertEqual(calc_resp.status_code, 401)

    def test_api_login_supports_email_and_phone_and_rate_limits_failures(self):
        # Login by 10-digit phone
        phone_resp = self.client.post(
            reverse("api_login"),
            data=json.dumps({"identifier": "9876543211", "password": "StrongPass#2026"}),
            content_type="application/json",
        )
        self.assertEqual(phone_resp.status_code, 200)
        self.assertEqual(phone_resp.json()["user"]["email"], "apibuyer@buildback.test")

        self.client.post(reverse("api_logout"))

        # 5 failed logins trigger 429 lockout
        for _ in range(5):
            fail = self.client.post(
                reverse("api_login"),
                data=json.dumps({"identifier": "apiseller@buildback.test", "password": "wrong"}),
                content_type="application/json",
            )
            self.assertEqual(fail.status_code, 400)

        locked = self.client.post(
            reverse("api_login"),
            data=json.dumps({"identifier": "apiseller@buildback.test", "password": "StrongPass#2026"}),
            content_type="application/json",
        )
        self.assertEqual(locked.status_code, 429)

    def test_api_register_choose_role_and_crud_flow(self):
        reg = self.client.post(
            reverse("api_register"),
            data=json.dumps(
                {
                    "name": "Fresh User",
                    "phone": "+91 9876543298",
                    "email": "freshapi@buildback.test",
                    "password1": "StrongPass#2026",
                    "password2": "StrongPass#2026",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reg.status_code, 201)
        self.assertEqual(reg.json()["next"], "/choose-role")

        role_resp = self.client.post(
            reverse("api_choose_role"),
            data=json.dumps({"role": User.ROLE_SELLER}),
            content_type="application/json",
        )
        self.assertEqual(role_resp.status_code, 200)
        self.assertEqual(role_resp.json()["redirect"], "/sell")

        with patch(
            "marketplace.api_views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/new.jpg",
        ):
            create_resp = self.client.post(
                reverse("api_materials"),
                data={
                    "name": "API Steel Rods",
                    "category": Material.CATEGORY_STEEL,
                    "quantity": "100",
                    "unit": "kg",
                    "original_price": "8000",
                    "selling_price": "5000",
                    "condition": Material.CONDITION_UNUSED,
                    "lat": "12.971600",
                    "lng": "77.594600",
                    "address": "MG Road, Bengaluru",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload("steel_rods.png")],
                },
            )
        self.assertEqual(create_resp.status_code, 201)
        mat_id = create_resp.json()["material"]["id"]

        dash = self.client.get(reverse("api_dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertTrue(dash.json()["ok"])

        my_list = self.client.get(reverse("api_my_listings"))
        self.assertEqual(my_list.status_code, 200)
        self.assertEqual(my_list.json()["dashboard"]["active_count"], 1)

        with patch(
            "marketplace.views.get_road_distance",
            return_value=RoadDistance(km=4.2, minutes=12, source="haversine_fallback"),
        ):
            calc = self.client.post(
                reverse("api_calculator_estimate"),
                data=json.dumps({"material_id": mat_id, "quantity_needed": 50, "vehicle": "auto"}),
                content_type="application/json",
            )
        self.assertEqual(calc.status_code, 200)
        self.assertTrue(calc.json()["ok"])

        # Non-owner cannot mark sold
        self.client.force_login(self.buyer)
        forbid = self.client.post(reverse("api_material_mark_sold", args=[mat_id]))
        self.assertEqual(forbid.status_code, 404)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_api_forgot_and_reset_password(self):
        resp = self.client.post(
            reverse("api_forgot_password"),
            data=json.dumps({"email": "apiseller@buildback.test"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"/reset/([^/\s]+)/([^/\s]+)/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        uidb64, token = match.group(1), match.group(2)

        confirm = self.client.post(
            reverse("api_reset_password"),
            data=json.dumps(
                {
                    "uidb64": uidb64,
                    "token": token,
                    "new_password1": "ResetApiPass#2026",
                    "new_password2": "ResetApiPass#2026",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(confirm.status_code, 200)

    def test_api_health_endpoint_reports_database_status(self):
        ok_resp = self.client.get(reverse("api_health"))
        self.assertEqual(ok_resp.status_code, 200)
        body = ok_resp.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["status"], "healthy")
        self.assertIn(body["database"], ("sqlite", "postgresql", "mysql"))

        with patch("marketplace.api_views.connection.ensure_connection", side_effect=DatabaseError("db down")):
            down_resp = self.client.get(reverse("api_health"))
        self.assertEqual(down_resp.status_code, 503)
        self.assertFalse(down_resp.json()["ok"])

    def test_api_rejects_mismatched_material_photo_category(self):
        self.client.force_login(self.seller)
        bad_post = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Porcelain Floor Tiles",
                "category": "tiles",
                "quantity": "10",
                "unit": "sq.ft",
                "original_price": "2000",
                "selling_price": "1200",
                "condition": "Unused",
                "lat": "12.9716",
                "lng": "77.5946",
                "address": "Bengaluru",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": make_png_upload("cement_bag.png"),
            },
        )
        self.assertEqual(bad_post.status_code, 400)
        self.assertIn("Cement", bad_post.json()["error"])

        browse = self.client.get(reverse("api_materials"))
        self.assertEqual(browse.status_code, 200)
        self.assertIn("vehicle_defaults", browse.json())

    def test_csrf_allows_vercel_origin_over_https(self):
        from django.test import Client

        csrf_client = Client(enforce_csrf_checks=True)
        with override_settings(CSRF_TRUSTED_ORIGINS=["https://*.vercel.app"]):
            csrf_get = csrf_client.get(reverse("api_csrf"))
            self.assertEqual(csrf_get.status_code, 200)
            token = csrf_client.cookies["csrftoken"].value
            login_resp = csrf_client.post(
                reverse("api_login"),
                data=json.dumps({"identifier": "apiseller@buildback.test", "password": "StrongPass#2026"}),
                content_type="application/json",
                HTTP_X_CSRFTOKEN=token,
                HTTP_ORIGIN="https://surplussmaterials-2wig.vercel.app",
                HTTP_REFERER="https://surplussmaterials-2wig.vercel.app/login/",
                secure=True,
            )
        self.assertEqual(login_resp.status_code, 200)
        self.assertTrue(login_resp.json()["ok"])

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        FRONTEND_URL="https://surplussmaterials.vercel.app",
    )
    def test_api_forgot_password_uses_https_vercel_frontend_url(self):
        resp = self.client.post(
            reverse("api_forgot_password"),
            data=json.dumps({"email": "apiseller@buildback.test"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://surplussmaterials.vercel.app/reset/", mail.outbox[0].body)

    def test_api_calculator_rejects_non_integer_material_id(self):
        self.client.force_login(self.buyer)
        resp = self.client.post(
            reverse("api_calculator_estimate"),
            data=json.dumps({"material_id": "not-an-id", "quantity_needed": 1}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["ok"])

    def test_buyer_cannot_publish_site_materials(self):
        self.client.force_login(self.buyer)
        resp = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Unauthorized Site Steel",
                "category": Material.CATEGORY_STEEL,
                "quantity": "50",
                "unit": "kg",
                "original_price": "5000",
                "selling_price": "2500",
                "condition": Material.CONDITION_UNUSED,
                "lat": "12.971600",
                "lng": "77.594600",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("steel_rods.png")],
            },
        )
        self.assertEqual(resp.status_code, 403)

    def test_protected_site_blocks_third_party_without_pin_and_allows_with_pin(self):
        self.client.force_login(self.seller)
        site_resp = self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "Skyline Tower Site",
                    "address": "Koramangala, Bengaluru",
                    "permit_ref": "RERA-KA-2026-101",
                    "lat": 12.9352,
                    "lng": 77.6245,
                    "radius_meters": 250,
                    "site_pin": "SITE8899",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(site_resp.status_code, 201)

        third_party = User.objects.create_user(
            email="thirdparty@buildback.test",
            name="Third Party",
            phone="+91 9876543288",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
        )
        self.client.force_login(third_party)

        # Inside protected site without PIN -> 403 blocked
        blocked = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Site Cement Bags",
                "category": Material.CATEGORY_CEMENT,
                "quantity": "20",
                "unit": "bags",
                "original_price": "8000",
                "selling_price": "4000",
                "condition": Material.CONDITION_UNUSED,
                "lat": "12.935300",
                "lng": "77.624600",
                "address": "Koramangala",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("cement_bags.png")],
            },
        )
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("Skyline Tower Site", blocked.json()["error"])

        # With valid Site Authorization PIN -> 201 allowed & site_pin_verified=True
        with patch(
            "marketplace.api_views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/site-cement.jpg",
        ):
            allowed = self.client.post(
                reverse("api_materials"),
                data={
                    "name": "Site Cement Bags",
                    "category": Material.CATEGORY_CEMENT,
                    "quantity": "20",
                    "unit": "bags",
                    "original_price": "8000",
                    "selling_price": "4000",
                    "condition": Material.CONDITION_UNUSED,
                    "lat": "12.935300",
                    "lng": "77.624600",
                    "address": "Koramangala",
                    "site_authorization_pin": "SITE8899",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload("cement_bags.png")],
                },
            )
        self.assertEqual(allowed.status_code, 201)
        self.assertTrue(allowed.json()["material"]["site_pin_verified"])

    def test_duplicate_third_party_photo_is_rejected_and_browse_shields_coords(self):
        # Create a textured 64x64 image so perceptual dHash & SHA-256 both track it.
        def textured_upload(name="site_tiles.png"):
            img = Image.new("RGB", (64, 64))
            for y in range(64):
                for x in range(64):
                    img.putpixel((x, y), ((x * 4) % 255, (y * 4) % 255, ((x + y) * 2) % 255))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            buf.seek(0)
            return SimpleUploadedFile(name, buf.read(), content_type="image/png")

        self.client.force_login(self.seller)
        with patch(
            "marketplace.api_views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/original-site.jpg",
        ):
            first = self.client.post(
                reverse("api_materials"),
                data={
                    "name": "Authentic Site Tiles",
                    "category": Material.CATEGORY_TILES,
                    "quantity": "30",
                    "unit": "sq.ft",
                    "original_price": "6000",
                    "selling_price": "3000",
                    "condition": Material.CONDITION_UNUSED,
                    "lat": "12.971600",
                    "lng": "77.594600",
                    "address": "Indiranagar",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [textured_upload("site_tiles.png")],
                },
            )
        self.assertEqual(first.status_code, 201)

        # Browse results should return obfuscated/approximate coordinates, not exact site pin.
        browse = self.client.get(reverse("api_materials"))
        self.assertEqual(browse.status_code, 200)
        matched = [r for r in browse.json()["results"] if r["name"] == "Authentic Site Tiles"][0]
        self.assertTrue(matched["location"]["is_approximate"])
        self.assertNotEqual(matched["location"]["lat"], 12.9716)

        # Another seller uploading the exact same photo is blocked.
        copycat = User.objects.create_user(
            email="copycat@buildback.test",
            name="Copycat",
            phone="+91 9876543277",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
        )
        self.client.force_login(copycat)
        dup_resp = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Copied Site Tiles",
                "category": Material.CATEGORY_TILES,
                "quantity": "30",
                "unit": "sq.ft",
                "original_price": "6000",
                "selling_price": "3000",
                "condition": Material.CONDITION_UNUSED,
                "lat": "12.975000",
                "lng": "77.598000",
                "address": "Indiranagar",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [textured_upload("copied_tiles.png")],
            },
        )
        self.assertEqual(dup_resp.status_code, 400)
        self.assertIn("another seller", dup_resp.json()["error"].lower())

    def test_site_owner_report_auto_quarantines_unauthorized_listing(self):
        # Register a protected site owned by self.seller near self.mat (12.9784, 77.6408)
        self.client.force_login(self.seller)
        self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "Indiranagar Construction Site",
                    "permit_ref": "BBMP-PERM-902",
                    "lat": 12.9784,
                    "lng": 77.6408,
                    "radius_meters": 250,
                    "site_pin": "OWNER99",
                }
            ),
            content_type="application/json",
        )

        # Another seller created a listing just outside or before site lock was added
        rogue = User.objects.create_user(
            email="rogue@buildback.test",
            name="Rogue Uploader",
            phone="+91 9876543266",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
        )
        rogue_mat = Material.objects.create(
            seller=rogue,
            name="Suspicious Site Bricks",
            category=Material.CATEGORY_BRICKS,
            quantity=Decimal("500.00"),
            unit="pieces",
            original_price=Decimal("5000.00"),
            selling_price=Decimal("2000.00"),
            condition=Material.CONDITION_UNUSED,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=rogue_mat.id,
            lat=Decimal("12.978500"),
            lng=Decimal("77.640900"),
            address="Indiranagar",
        )

        report_resp = self.client.post(
            reverse("api_material_report", args=[rogue_mat.id]),
            data=json.dumps(
                {
                    "reason": "unauthorized_site",
                    "details": "Worker uploaded our site bricks without permission.",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(report_resp.status_code, 201)
        self.assertTrue(report_resp.json()["quarantined"])
        rogue_mat.refresh_from_db()
        self.assertEqual(rogue_mat.status, Material.STATUS_UNDER_REVIEW)

        # Contact info is hidden while under review
        detail_resp = self.client.get(reverse("api_material_detail", args=[rogue_mat.id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.json()["material"]["seller"]["phone"], "")

    def test_buyer_partial_quantity_purchase_updates_seller_and_remaining_stock(self):
        ten_mat = Material.objects.create(
            seller=self.seller,
            name="UltraTech Cement Bags",
            category=Material.CATEGORY_CEMENT,
            quantity=Decimal("10.00"),
            unit="bags",
            original_price=Decimal("4000.00"),
            selling_price=Decimal("2500.00"),
            condition=Material.CONDITION_UNUSED,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=ten_mat.id,
            lat=Decimal("12.971600"),
            lng=Decimal("77.594600"),
            address="MG Road, Bengaluru",
        )

        # Seller cannot buy their own listing
        self.client.force_login(self.seller)
        self_buy = self.client.post(
            reverse("api_material_buy", args=[ten_mat.id]),
            data=json.dumps({"quantity_bought": 2}),
            content_type="application/json",
        )
        self.assertEqual(self_buy.status_code, 400)

        # Buyer buys 8 out of 10
        self.client.force_login(self.buyer)
        buy_resp = self.client.post(
            reverse("api_material_buy", args=[ten_mat.id]),
            data=json.dumps({"quantity_bought": 8, "note": "Picking up with mini-truck"}),
            content_type="application/json",
        )
        self.assertEqual(buy_resp.status_code, 201)
        body = buy_resp.json()
        self.assertEqual(body["purchase"]["quantity_bought"], 8.0)
        self.assertEqual(body["purchase"]["remaining_after"], 2.0)
        self.assertEqual(body["purchase"]["total_amount"], 2000.0)
        self.assertEqual(body["material"]["initial_quantity"], 10.0)
        self.assertEqual(body["material"]["remaining_quantity"], 2.0)
        self.assertEqual(body["material"]["sold_quantity"], 8.0)
        self.assertEqual(body["material"]["status"], Material.STATUS_AVAILABLE)
        self.assertEqual(body["material"]["selling_price"], 500.0)

        # Cannot buy 3 when only 2 remain
        over_buy = self.client.post(
            reverse("api_material_buy", args=[ten_mat.id]),
            data=json.dumps({"quantity_bought": 3}),
            content_type="application/json",
        )
        self.assertEqual(over_buy.status_code, 400)

        # Seller sees the 8-of-10 buyer update in My Listings and can acknowledge it
        self.client.force_login(self.seller)
        my_resp = self.client.get(reverse("api_my_listings"))
        self.assertEqual(my_resp.status_code, 200)
        my_data = my_resp.json()
        self.assertEqual(my_data["dashboard"]["unacknowledged_sales_count"], 1)
        self.assertEqual(my_data["dashboard"]["total_units_sold"], 8.0)
        self.assertEqual(my_data["recent_purchases"][0]["quantity_bought"], 8.0)
        self.assertEqual(my_data["recent_purchases"][0]["remaining_after"], 2.0)
        self.assertEqual(my_data["recent_purchases"][0]["buyer_name"], "API Buyer")

        ack_resp = self.client.post(reverse("api_my_listings_acknowledge_sales"))
        self.assertEqual(ack_resp.status_code, 200)
        self.assertEqual(ack_resp.json()["acknowledged"], 1)

        # Buyer buys the remaining 2 -> listing becomes Sold (0 remaining)
        self.client.force_login(self.buyer)
        final_buy = self.client.post(
            reverse("api_material_buy", args=[ten_mat.id]),
            data=json.dumps({"quantity_bought": 2}),
            content_type="application/json",
        )
        self.assertEqual(final_buy.status_code, 201)
        self.assertEqual(final_buy.json()["material"]["status"], Material.STATUS_SOLD)
        self.assertEqual(final_buy.json()["material"]["remaining_quantity"], 0.0)
        self.assertEqual(final_buy.json()["material"]["sold_quantity"], 10.0)

    def test_same_area_radius_cap_overlap_block_neighbor_safe_and_dispute(self):
        self.client.force_login(self.seller)

        # Radius > 300 m is rejected
        too_wide = self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "Too Wide Site",
                    "permit_ref": "RERA-2026-01",
                    "lat": 12.9716,
                    "lng": 77.5946,
                    "radius_meters": 1500,
                    "site_pin": "PIN1111",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(too_wide.status_code, 400)

        # Valid 100 m plot lock succeeds
        site_a = self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "Plot A - Emerald",
                    "permit_ref": "RERA-2026-A1",
                    "lat": 12.9716,
                    "lng": 77.5946,
                    "radius_meters": 100,
                    "site_pin": "PLOTA123",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(site_a.status_code, 201)
        site_a_id = site_a.json()["site"]["id"]

        # Overlapping site registration in same plot by another seller returns 409
        neighbor = User.objects.create_user(
            email="neighbor@buildback.test",
            name="Neighbor Builder",
            phone="+91 9876543255",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
        )
        self.client.force_login(neighbor)
        overlap_resp = self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "Squatter Plot A",
                    "permit_ref": "FAKE-9999",
                    "lat": 12.9717,
                    "lng": 77.5947,
                    "radius_meters": 150,
                    "site_pin": "SQUAT99",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(overlap_resp.status_code, 409)

        # Legitimate neighbor ~180 m away registers their own 100 m plot cleanly and passes site check
        site_b = self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "Plot B - Neighbor Site",
                    "permit_ref": "RERA-2026-B2",
                    "lat": 12.9732,
                    "lng": 77.5946,
                    "radius_meters": 100,
                    "site_pin": "PLOTB456",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(site_b.status_code, 201)

        check_b = self.client.get(reverse("api_site_check"), {"lat": "12.9732", "lng": "77.5946"})
        self.assertEqual(check_b.status_code, 200)
        self.assertTrue(check_b.json()["is_owner"])
        self.assertFalse(check_b.json()["requires_pin"])

        # Two unique ownership disputes revoke a disputed site lock
        d1 = self.client.post(
            reverse("api_site_dispute", args=[site_a_id]),
            data=json.dumps({"claimant_permit_ref": "BBMP-OWNER-1", "details": "Our active building permit."}),
            content_type="application/json",
        )
        self.assertEqual(d1.status_code, 201)
        self.assertFalse(d1.json()["revoked"])

        challenger2 = User.objects.create_user(
            email="owner2@buildback.test",
            name="Co-Owner",
            phone="+91 9876543244",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
        )
        self.client.force_login(challenger2)
        d2 = self.client.post(
            reverse("api_site_dispute", args=[site_a_id]),
            data=json.dumps({"claimant_permit_ref": "BBMP-OWNER-2", "details": "Verified site partner."}),
            content_type="application/json",
        )
        self.assertEqual(d2.status_code, 201)
        self.assertTrue(d2.json()["revoked"])
