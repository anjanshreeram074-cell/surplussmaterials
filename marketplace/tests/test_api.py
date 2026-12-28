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


def make_proof_png_upload(name="proof_doc.png", seed=17):
    img = Image.new("RGB", (48, 48), (245, 242, 232))
    for y in range(48):
        for x in range(48):
            if (x + y + seed) % 5 == 0:
                img.putpixel((x, y), (35, 65, 110))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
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
        mail.outbox.clear()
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
        self.assertTrue(reg.json()["requires_email_verification"])
        self.assertEqual(reg.json()["next"], "/verify-email")
        self.assertEqual(len(mail.outbox), 1)
        otp_match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(otp_match)
        otp_code = otp_match.group(1)

        role_resp = self.client.post(
            reverse("api_choose_role"),
            data=json.dumps({"role": User.ROLE_SELLER}),
            content_type="application/json",
        )
        self.assertEqual(role_resp.status_code, 200)
        self.assertEqual(role_resp.json()["redirect"], "/sell")

        # Unverified email seller is blocked from publishing until OTP is verified
        blocked_create = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Blocked Before OTP",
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
        self.assertEqual(blocked_create.status_code, 403)

        verify_resp = self.client.post(
            reverse("api_verify_email_otp"),
            data=json.dumps({"code": otp_code}),
            content_type="application/json",
        )
        self.assertEqual(verify_resp.status_code, 200)
        self.assertTrue(verify_resp.json()["user"]["is_email_verified"])

        # Newly registered unverified-owner user must supply proof + live challenge even on open plots
        ch_resp = self.client.get(reverse("api_verification_challenge"))
        self.assertEqual(ch_resp.status_code, 200)
        ch_code = ch_resp.json()["challenge_code"]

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
                    "owner_claim": "direct_owner",
                    "owner_proof_type": "purchase_invoice",
                    "owner_doc_ref": "INV-STEEL-2026-44",
                    "verification_code": ch_code,
                    "proof_image": make_proof_png_upload("steel_invoice.png", seed=3),
                    "lat": "12.971600",
                    "lng": "77.594600",
                    "address": "MG Road, Bengaluru",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload("steel_rods.png")],
                },
            )
        self.assertEqual(create_resp.status_code, 201)
        self.assertTrue(create_resp.json()["pending_owner_verification"])
        mat_id = create_resp.json()["material"]["id"]

        # While pending proof verification, buyers cannot see it and staff must approve first
        staff_admin = User.objects.create_superuser(
            email="mod@buildback.test",
            name="Moderator",
            phone="+91 9000000001",
            password="StrongPass#2026",
        )
        self.client.force_login(staff_admin)
        approve_verify = self.client.post(
            reverse("api_material_verify_ownership", args=[mat_id]),
            data=json.dumps({"decision": "approve"}),
            content_type="application/json",
        )
        self.assertEqual(approve_verify.status_code, 200)
        self.assertEqual(approve_verify.json()["status"], Material.STATUS_AVAILABLE)

        fresh_user = User.objects.get(email="freshapi@buildback.test")
        self.client.force_login(fresh_user)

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

    @override_settings(EMAIL_STRICT_DOMAIN_CHECK=True)
    def test_real_email_existence_blocks_dummy_and_nonexistent_domains(self):
        # Disposable/temporary inbox domain rejected
        disp = self.client.post(
            reverse("api_check_email"),
            data=json.dumps({"email": "builder99@mailinator.com"}),
            content_type="application/json",
        )
        self.assertEqual(disp.status_code, 400)

        # Dummy local-part pattern rejected
        dummy = self.client.post(
            reverse("api_check_email"),
            data=json.dumps({"email": "dummy@gmail.com"}),
            content_type="application/json",
        )
        self.assertEqual(dummy.status_code, 400)

        # Non-existent domain fails DNS resolution check
        with patch("marketplace.services.email_validation.socket.getaddrinfo", side_effect=OSError("NXDOMAIN")):
            missing_dom = self.client.post(
                reverse("api_check_email"),
                data=json.dumps({"email": "realperson@no-such-domain-buildback-xyz.com"}),
                content_type="application/json",
            )
        self.assertEqual(missing_dom.status_code, 400)

        # Domain typo detection suggests the intended real provider
        typo = self.client.post(
            reverse("api_check_email"),
            data=json.dumps({"email": "ananya@gmial.com"}),
            content_type="application/json",
        )
        self.assertEqual(typo.status_code, 400)
        self.assertIn("gmail.com", typo.json()["error"])

        # Valid real email domain passes DNS resolution
        with patch("marketplace.services.email_validation.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("142.250.1.1", 25))]):
            ok_resp = self.client.post(
                reverse("api_check_email"),
                data=json.dumps({"email": "ananya.rao@realcompany.in"}),
                content_type="application/json",
            )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertTrue(ok_resp.json()["valid"])

        # Resend HTTPS API path works when EMAIL_BACKEND is not locmem and RESEND_API_KEY is configured
        from marketplace.services.email_validation import send_transactional_email

        class FakeHttpResp:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend"):
            with patch.dict("os.environ", {"RESEND_API_KEY": "re_test_123"}):
                with patch("marketplace.services.email_validation.urllib.request.urlopen", return_value=FakeHttpResp()) as mock_open:
                    sent, warn = send_transactional_email(
                        subject="OTP",
                        message="123456",
                        recipient_list=["ananya@gmail.com"],
                    )
        self.assertTrue(sent)
        self.assertEqual(warn, "")
        mock_open.assert_called_once()

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    def test_register_handles_smtp_connection_failure_gracefully(self):
        with patch("marketplace.services.email_validation.send_mail", side_effect=OSError("SMTP port blocked")):
            reg = self.client.post(
                reverse("api_register"),
                data=json.dumps(
                    {
                        "name": "SMTP Fallback User",
                        "phone": "+91 9876543261",
                        "email": "smtpfallback@buildback.test",
                        "password1": "StrongPass#2026",
                        "password2": "StrongPass#2026",
                    }
                ),
                content_type="application/json",
            )
        self.assertEqual(reg.status_code, 201)
        body = reg.json()
        self.assertTrue(body["requires_email_verification"])
        self.assertFalse(body["email_sent"])
        self.assertTrue(bool(body["delivery_warning"]))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_email_otp_and_site_pin_rate_limiting(self):
        # 1. Per-email password reset rate limit -> 429 on 6th request
        for _ in range(5):
            r = self.client.post(
                reverse("api_forgot_password"),
                data=json.dumps({"email": "apiseller@buildback.test"}),
                content_type="application/json",
            )
            self.assertEqual(r.status_code, 200)
        throttled_email = self.client.post(
            reverse("api_forgot_password"),
            data=json.dumps({"email": "apiseller@buildback.test"}),
            content_type="application/json",
        )
        self.assertEqual(throttled_email.status_code, 429)

        # 2. Password reset confirm rate limit -> 429 after 5 attempts on UID
        for _ in range(5):
            bad_reset = self.client.post(
                reverse("api_reset_password"),
                data=json.dumps(
                    {
                        "uidb64": "MQ",
                        "token": "invalid-token",
                        "new_password1": "StrongPass#2026",
                        "new_password2": "StrongPass#2026",
                    }
                ),
                content_type="application/json",
            )
            self.assertEqual(bad_reset.status_code, 400)
        throttled_confirm = self.client.post(
            reverse("api_reset_password"),
            data=json.dumps(
                {
                    "uidb64": "MQ",
                    "token": "invalid-token",
                    "new_password1": "StrongPass#2026",
                    "new_password2": "StrongPass#2026",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(throttled_confirm.status_code, 429)

        # 3. Wrong OTP rate limit -> 429 after 5 failed attempts
        unverified_reg = self.client.post(
            reverse("api_register"),
            data=json.dumps(
                {
                    "name": "OTP Tester",
                    "phone": "+91 9876543288",
                    "email": "otptester@buildback.test",
                    "password1": "StrongPass#2026",
                    "password2": "StrongPass#2026",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(unverified_reg.status_code, 201)
        for _ in range(5):
            bad_otp = self.client.post(
                reverse("api_verify_email_otp"),
                data=json.dumps({"code": "000000"}),
                content_type="application/json",
            )
            self.assertEqual(bad_otp.status_code, 400)
        locked_otp = self.client.post(
            reverse("api_verify_email_otp"),
            data=json.dumps({"code": "000000"}),
            content_type="application/json",
        )
        self.assertEqual(locked_otp.status_code, 429)

        # 4. Site Authorization PIN brute-force rate limit -> 429 after 5 wrong attempts
        self.client.force_login(self.seller)
        site_resp = self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "Rate Limited Plot",
                    "permit_ref": "RERA-2026-RL",
                    "lat": 12.9610,
                    "lng": 77.6100,
                    "radius_meters": 150,
                    "site_pin": "REALPIN9",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(site_resp.status_code, 201)

        intruder = User.objects.create_user(
            email="intruder@buildback.test",
            name="Intruder Seller",
            phone="+91 9876543277",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
        )
        self.client.force_login(intruder)
        for i in range(5):
            wrong_pin = self.client.post(
                reverse("api_materials"),
                data={
                    "name": f"Intruder Tiles {i}",
                    "category": Material.CATEGORY_TILES,
                    "quantity": "20",
                    "unit": "sq.ft",
                    "original_price": "2000",
                    "selling_price": "1000",
                    "condition": Material.CONDITION_UNUSED,
                    "lat": "12.961100",
                    "lng": "77.610100",
                    "address": "Protected Plot",
                    "site_authorization_pin": f"BAD{i}99",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload(f"tiles_{i}.png")],
                },
            )
            self.assertEqual(wrong_pin.status_code, 403)

        pin_throttled = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Intruder Tiles Blocked",
                "category": Material.CATEGORY_TILES,
                "quantity": "20",
                "unit": "sq.ft",
                "original_price": "2000",
                "selling_price": "1000",
                "condition": Material.CONDITION_UNUSED,
                "lat": "12.961100",
                "lng": "77.610100",
                "address": "Protected Plot",
                "site_authorization_pin": "REALPIN9",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("tiles_6.png")],
            },
        )
        self.assertEqual(pin_throttled.status_code, 429)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_inside_house_proof_and_owner_approval_flow(self):
        self.client.force_login(self.seller)

        # 1. Inside house listing requires live challenge code + private proof photo
        missing_proof = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Living Room Extra Marble",
                "category": Material.CATEGORY_TILES,
                "quantity": "30",
                "unit": "sq.ft",
                "original_price": "6000",
                "selling_price": "3500",
                "condition": Material.CONDITION_UNUSED,
                "location_context": Material.CONTEXT_HOUSE,
                "owner_claim": "direct_owner",
                "lat": "12.971600",
                "lng": "77.594600",
                "address": "HSR Layout House",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("house_tiles.png")],
            },
        )
        self.assertEqual(missing_proof.status_code, 400)

        challenge_resp = self.client.get(reverse("api_verification_challenge"))
        self.assertEqual(challenge_resp.status_code, 200)
        code = challenge_resp.json()["challenge_code"]

        with patch(
            "marketplace.api_views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/house_ok.jpg",
        ):
            house_ok = self.client.post(
                reverse("api_materials"),
                data={
                    "name": "Living Room Extra Marble",
                    "category": Material.CATEGORY_TILES,
                    "quantity": "30",
                    "unit": "sq.ft",
                    "original_price": "6000",
                    "selling_price": "3500",
                    "condition": Material.CONDITION_UNUSED,
                    "location_context": Material.CONTEXT_HOUSE,
                    "owner_claim": "direct_owner",
                    "owner_proof_type": "purchase_invoice",
                    "owner_doc_ref": "INV-HOUSE-8821",
                    "verification_code": code,
                    "proof_image": make_proof_png_upload("proof_bill.png", seed=11),
                    "lat": "12.971600",
                    "lng": "77.594600",
                    "address": "HSR Layout House",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload("house_marble_2.png")],
                },
            )
        self.assertEqual(house_ok.status_code, 201)
        house_mat_id = house_ok.json()["material"]["id"]
        self.assertTrue(house_ok.json()["material"]["owner_verified"])
        self.assertNotIn("owner_proof_url", house_ok.json()["material"])

        # 2. On-behalf upload ("owner is someone else") rejects self-email and otherwise holds in pending_owner
        self_email = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Someone Else Cement",
                "category": Material.CATEGORY_CEMENT,
                "quantity": "15",
                "unit": "bags",
                "original_price": "6000",
                "selling_price": "4000",
                "condition": Material.CONDITION_UNUSED,
                "location_context": Material.CONTEXT_HOUSE,
                "owner_claim": "on_behalf",
                "property_owner_name": "Self Trick",
                "property_owner_email": "apiseller@buildback.test",
                "property_owner_phone": "+91 9876500000",
                "lat": "12.971600",
                "lng": "77.594600",
                "address": "Inside Villa 12",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("cement_bags.png")],
            },
        )
        self.assertEqual(self_email.status_code, 400)

        mail.outbox.clear()
        with patch(
            "marketplace.api_views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/villa_cement.jpg",
        ):
            pending_resp = self.client.post(
                reverse("api_materials"),
                data={
                    "name": "Villa 12 Leftover Cement",
                    "category": Material.CATEGORY_CEMENT,
                    "quantity": "15",
                    "unit": "bags",
                    "original_price": "6000",
                    "selling_price": "4000",
                    "condition": Material.CONDITION_UNUSED,
                    "location_context": Material.CONTEXT_HOUSE,
                    "owner_claim": "on_behalf",
                    "property_owner_name": "Ramesh Homeowner",
                    "property_owner_email": "ramesh.owner@buildback.test",
                    "property_owner_phone": "+91 9876500012",
                    "lat": "12.971600",
                    "lng": "77.594600",
                    "address": "Inside Villa 12",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload("cement_bags_2.png")],
                },
            )
        self.assertEqual(pending_resp.status_code, 201)
        self.assertTrue(pending_resp.json()["pending_owner_approval"])
        pending_id = pending_resp.json()["material"]["id"]

        # Hidden from buyers until real owner approves
        self.client.force_login(self.buyer)
        buyer_detail = self.client.get(reverse("api_material_detail", args=[pending_id]))
        self.assertEqual(buyer_detail.status_code, 404)
        buyer_browse = self.client.get(reverse("api_materials"), {"q": "Villa 12 Leftover Cement"})
        self.assertEqual(buyer_browse.json()["count"], 0)

        # Real owner opens approval link sent to ramesh.owner@buildback.test (works without login)
        self.client.logout()
        self.assertEqual(len(mail.outbox), 1)
        tok_match = re.search(r"/owner-approval/([A-Za-z0-9_-]+)", mail.outbox[0].body)
        self.assertIsNotNone(tok_match)
        approval_token = tok_match.group(1)

        approval_get = self.client.get(reverse("api_owner_approval", args=[approval_token]))
        self.assertEqual(approval_get.status_code, 200)
        self.assertEqual(approval_get.json()["approval"]["material"]["id"], pending_id)

        approve_post = self.client.post(
            reverse("api_owner_approval", args=[approval_token]),
            data=json.dumps({"decision": "approve", "decision_note": "Approved for contractor pickup."}),
            content_type="application/json",
        )
        self.assertEqual(approve_post.status_code, 200)
        self.assertEqual(approve_post.json()["material_status"], Material.STATUS_AVAILABLE)

        # Now buyer can see it and inspect it
        self.client.force_login(self.buyer)
        buyer_after = self.client.get(reverse("api_material_detail", args=[pending_id]))
        self.assertEqual(buyer_after.status_code, 200)
        self.assertTrue(buyer_after.json()["material"]["owner_verified"])
        self.assertNotEqual(house_mat_id, pending_id)

        # 3. Real owner rejecting an unauthorized on-behalf upload moves it to under_review (hidden from buyers)
        self.client.force_login(self.seller)
        mail.outbox.clear()
        with patch(
            "marketplace.api_views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/unauth.jpg",
        ):
            unauth_resp = self.client.post(
                reverse("api_materials"),
                data={
                    "name": "Unauthorized House Bricks",
                    "category": Material.CATEGORY_BRICKS,
                    "quantity": "500",
                    "unit": "pieces",
                    "original_price": "5000",
                    "selling_price": "2500",
                    "condition": Material.CONDITION_UNUSED,
                    "location_context": Material.CONTEXT_HOUSE,
                    "owner_claim": "on_behalf",
                    "property_owner_name": "Kavita Owner",
                    "property_owner_email": "kavita.owner@buildback.test",
                    "property_owner_phone": "+91 9876500099",
                    "lat": "12.971600",
                    "lng": "77.594600",
                    "address": "House 99 Indiranagar",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload("bricks_unauth.png")],
                },
            )
        self.assertEqual(unauth_resp.status_code, 201)
        unauth_id = unauth_resp.json()["material"]["id"]
        rej_match = re.search(r"/owner-approval/([A-Za-z0-9_-]+)", mail.outbox[0].body)
        self.assertIsNotNone(rej_match)
        rej_token = rej_match.group(1)

        self.client.logout()
        rej_post = self.client.post(
            reverse("api_owner_approval", args=[rej_token]),
            data=json.dumps({"decision": "reject", "decision_note": "Never gave permission."}),
            content_type="application/json",
        )
        self.assertEqual(rej_post.status_code, 200)
        self.assertEqual(rej_post.json()["material_status"], Material.STATUS_UNDER_REVIEW)

        self.client.force_login(self.buyer)
        buyer_unauth = self.client.get(reverse("api_materials"), {"q": "Unauthorized House Bricks"})
        self.assertEqual(buyer_unauth.json()["count"], 0)
        self.assertIsNotNone(unauth_id)

    def test_impostor_claiming_to_be_owner_is_blocked_held_and_quarantined(self):
        # Brand new public signup starts with is_verified_owner=False
        impostor = User.objects.create_user(
            email="impostor@buildback.test",
            name="Rogue Impostor",
            phone="+91 9876543201",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
            is_verified_owner=False,
        )
        self.client.force_login(impostor)

        ch_resp = self.client.get(reverse("api_verification_challenge"))
        self.assertEqual(ch_resp.status_code, 200)
        ch_code = ch_resp.json()["challenge_code"]

        # 1. Impostor tries "construction_site" + "direct_owner" without proof/challenge -> 400 blocked (no bypass)
        no_proof = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Stolen Site Rebar",
                "category": Material.CATEGORY_STEEL,
                "quantity": "50",
                "unit": "kg",
                "original_price": "5000",
                "selling_price": "2500",
                "condition": Material.CONDITION_UNUSED,
                "location_context": Material.CONTEXT_SITE,
                "owner_claim": "direct_owner",
                "lat": "12.950100",
                "lng": "77.600100",
                "address": "Unregistered Plot 7",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("rebar.png")],
            },
        )
        self.assertEqual(no_proof.status_code, 400)

        # 2. Uploading the exact same image as both material photo and proof_image is rejected -> 400
        same_img_proof = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Stolen Site Rebar",
                "category": Material.CATEGORY_STEEL,
                "quantity": "50",
                "unit": "kg",
                "original_price": "5000",
                "selling_price": "2500",
                "condition": Material.CONDITION_UNUSED,
                "location_context": Material.CONTEXT_SITE,
                "owner_claim": "direct_owner",
                "owner_proof_type": "purchase_invoice",
                "owner_doc_ref": "INV-998811",
                "verification_code": ch_code,
                "proof_image": make_png_upload("same_photo.png"),
                "lat": "12.950100",
                "lng": "77.600100",
                "address": "Unregistered Plot 7",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("rebar.png")],
            },
        )
        self.assertEqual(same_img_proof.status_code, 400)
        self.assertIn("proof", same_img_proof.json()["error"].lower())

        # 3. Dummy document reference (e.g. 12345) is rejected -> 400
        dummy_ref = self.client.post(
            reverse("api_materials"),
            data={
                "name": "Stolen Site Rebar",
                "category": Material.CATEGORY_STEEL,
                "quantity": "50",
                "unit": "kg",
                "original_price": "5000",
                "selling_price": "2500",
                "condition": Material.CONDITION_UNUSED,
                "location_context": Material.CONTEXT_SITE,
                "owner_claim": "direct_owner",
                "owner_proof_type": "purchase_invoice",
                "owner_doc_ref": "12345",
                "verification_code": ch_code,
                "proof_image": make_proof_png_upload("valid_proof.png", seed=29),
                "lat": "12.950100",
                "lng": "77.600100",
                "address": "Unregistered Plot 7",
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
                "images": [make_png_upload("rebar.png")],
            },
        )
        self.assertEqual(dummy_ref.status_code, 400)

        # 4. Even with valid-looking proof files, unverified direct-owner self-claim is HELD hidden in pending_verify
        with patch(
            "marketplace.api_views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/held.jpg",
        ):
            held_resp = self.client.post(
                reverse("api_materials"),
                data={
                    "name": "Held Impostor Rebar",
                    "category": Material.CATEGORY_STEEL,
                    "quantity": "50",
                    "unit": "kg",
                    "original_price": "5000",
                    "selling_price": "2500",
                    "condition": Material.CONDITION_UNUSED,
                    "location_context": Material.CONTEXT_SITE,
                    "owner_claim": "direct_owner",
                    "owner_proof_type": "purchase_invoice",
                    "owner_doc_ref": "INV-KA-2026-7712",
                    "verification_code": ch_code,
                    "proof_image": make_proof_png_upload("valid_proof.png", seed=31),
                    "lat": "12.950100",
                    "lng": "77.600100",
                    "address": "Unregistered Plot 7",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_png_upload("rebar.png")],
                },
            )
        self.assertEqual(held_resp.status_code, 201)
        self.assertTrue(held_resp.json()["pending_owner_verification"])
        held_id = held_resp.json()["material"]["id"]

        # Hidden from buyers (404 detail, 0 browse results) and cannot be self-approved by non-staff
        self.assertEqual(
            self.client.post(
                reverse("api_material_verify_ownership", args=[held_id]),
                data=json.dumps({"decision": "approve"}),
                content_type="application/json",
            ).status_code,
            403,
        )
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("api_material_detail", args=[held_id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("api_materials"), {"q": "Held Impostor Rebar"}).json()["count"], 0)

        # 5. If another verified seller's un-pinned listing sits at Plot 7 and real owner registers a Site Lock,
        # existing unverified listings in that plot are retroactively quarantined
        early_squatter = User.objects.create_user(
            email="squatter@buildback.test",
            name="Early Squatter",
            phone="+91 9876543202",
            password="StrongPass#2026",
            role=User.ROLE_SELLER,
            is_verified_owner=True,
        )
        squat_mat = Material.objects.create(
            seller=early_squatter,
            name="Early Plot 7 Cement",
            category=Material.CATEGORY_CEMENT,
            quantity=Decimal("10.00"),
            unit="bags",
            original_price=Decimal("4000.00"),
            selling_price=Decimal("2200.00"),
            condition=Material.CONDITION_UNUSED,
            site_pin_verified=False,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=squat_mat.id,
            lat=Decimal("12.950100"),
            lng=Decimal("77.600100"),
            address="Plot 7",
        )

        self.client.force_login(self.seller)
        lock_resp = self.client.post(
            reverse("api_sites"),
            data=json.dumps(
                {
                    "site_name": "True Owner Plot 7",
                    "permit_ref": "BBMP-PERM-777",
                    "lat": 12.9501,
                    "lng": 77.6001,
                    "radius_meters": 150,
                    "site_pin": "REALOWN7",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(lock_resp.status_code, 201)
        self.assertGreaterEqual(lock_resp.json()["quarantined_existing_count"], 1)
        squat_mat.refresh_from_db()
        self.assertEqual(squat_mat.status, Material.STATUS_UNDER_REVIEW)

        # Unapproved/quarantined listings cannot be marked sold via API
        self.client.force_login(early_squatter)
        mark_quarantined = self.client.post(reverse("api_material_mark_sold", args=[squat_mat.id]))
        self.assertEqual(mark_quarantined.status_code, 400)

    def test_edit_preserves_house_ownership_fields_and_resets_pin_flag_on_relocation(self):
        self.client.force_login(self.seller)
        house_mat = Material.objects.create(
            seller=self.seller,
            name="House Granites",
            category=Material.CATEGORY_TILES,
            quantity=Decimal("20.00"),
            unit="sq.ft",
            original_price=Decimal("4000.00"),
            selling_price=Decimal("2000.00"),
            condition=Material.CONDITION_UNUSED,
            location_context=Material.CONTEXT_HOUSE,
            owner_proof_type="purchase_invoice",
            owner_doc_ref="INV-KEEP-7788",
            owner_verified=True,
            site_pin_verified=True,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=house_mat.id,
            lat=Decimal("12.971600"),
            lng=Decimal("77.594600"),
            address="HSR Layout",
        )
        img = house_mat.images.create(
            image_url="https://res.cloudinary.com/demo/image/upload/granite.jpg",
            position=0,
        )

        # Editing via /edit/ without resending house ownership fields preserves them, and drops site_pin_verified when moved off a protected site
        edit_resp = self.client.post(
            reverse("api_material_edit", args=[house_mat.id]),
            data={
                "name": "House Granites Updated",
                "category": Material.CATEGORY_TILES,
                "quantity": "18",
                "unit": "sq.ft",
                "original_price": "4000",
                "selling_price": "1900",
                "condition": Material.CONDITION_UNUSED,
                "lat": "12.980000",
                "lng": "77.610000",
                "address": "New Unprotected Pin",
                "keep_image_ids": [str(img.id)],
                "confirm_actual_photos": "on",
                "confirm_site_authorization": "on",
            },
        )
        self.assertEqual(edit_resp.status_code, 200, edit_resp.json())
        house_mat.refresh_from_db()
        self.assertEqual(house_mat.location_context, Material.CONTEXT_HOUSE)
        self.assertEqual(house_mat.owner_doc_ref, "INV-KEEP-7788")
        self.assertFalse(house_mat.site_pin_verified)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_phone_otp_login_otp_and_forgot_password_otp_reset_flows(self):
        # 1. Dummy repeated/sequential phone numbers rejected on registration
        bad_phone = self.client.post(
            reverse("api_register"),
            data=json.dumps(
                {
                    "name": "Dummy Phone User",
                    "phone": "9999999999",
                    "email": "realphonecheck@buildback.test",
                    "password1": "StrongPass#2026",
                    "password2": "StrongPass#2026",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(bad_phone.status_code, 400)
        self.assertIn("phone", bad_phone.json()["errors"])

        # 2. Register real user -> is_phone_verified starts False, send & verify SMS OTP via Twilio mock
        reg = self.client.post(
            reverse("api_register"),
            data=json.dumps(
                {
                    "name": "Phone Verify User",
                    "phone": "+91 9876501122",
                    "email": "phoneverify@buildback.test",
                    "password1": "StrongPass#2026",
                    "password2": "StrongPass#2026",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reg.status_code, 201)
        self.assertFalse(reg.json()["user"]["is_phone_verified"])

        class FakeSmsResp:
            status = 201
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        captured_sms_body = {}
        def fake_twilio(req, timeout=8):
            captured_sms_body["raw"] = req.data.decode("utf-8")
            return FakeSmsResp()

        with patch.dict(
            "os.environ",
            {
                "TWILIO_ACCOUNT_SID": "AC123",
                "TWILIO_AUTH_TOKEN": "tok123",
                "TWILIO_FROM_NUMBER": "+15005550006",
            },
        ):
            with patch("marketplace.services.phone_validation.urllib.request.urlopen", side_effect=fake_twilio):
                sms_send = self.client.post(reverse("api_send_phone_otp"), data="{}", content_type="application/json")
        self.assertEqual(sms_send.status_code, 200)
        self.assertTrue(sms_send.json()["sms_sent"])
        sms_otp = re.search(r"\b(\d{6})\b", urllib_unquote_from_test(captured_sms_body["raw"]))
        self.assertIsNotNone(sms_otp)

        # Wrong phone OTP fails & valid SMS OTP verifies phone number
        self.assertEqual(
            self.client.post(
                reverse("api_verify_phone_otp"),
                data=json.dumps({"code": "000000"}),
                content_type="application/json",
            ).status_code,
            400,
        )
        phone_ok = self.client.post(
            reverse("api_verify_phone_otp"),
            data=json.dumps({"code": sms_otp.group(1)}),
            content_type="application/json",
        )
        self.assertEqual(phone_ok.status_code, 200)
        self.assertTrue(phone_ok.json()["user"]["is_phone_verified"])

        # 3. Login 2FA OTP verification flow when REQUIRE_LOGIN_OTP=True & email/sms configured
        self.client.post(reverse("api_logout"))
        mail.outbox.clear()
        with override_settings(REQUIRE_LOGIN_OTP=True, EMAIL_HOST="smtp.test.local"):
            login_step1 = self.client.post(
                reverse("api_login"),
                data=json.dumps({"identifier": "apiseller@buildback.test", "password": "StrongPass#2026"}),
                content_type="application/json",
            )
        self.assertEqual(login_step1.status_code, 200)
        self.assertTrue(login_step1.json()["requires_login_verification"])
        self.assertEqual(self.client.get(reverse("api_me")).status_code, 401)
        login_otp_match = re.search(r"\b(\d{6})\b", mail.outbox[-1].body)
        self.assertIsNotNone(login_otp_match)

        login_step2 = self.client.post(
            reverse("api_verify_login_otp"),
            data=json.dumps({"code": login_otp_match.group(1)}),
            content_type="application/json",
        )
        self.assertEqual(login_step2.status_code, 200)
        self.assertEqual(self.client.get(reverse("api_me")).status_code, 200)

        # 4. Forgot password via phone number issues 6-digit OTP & resets password inline
        self.client.post(reverse("api_logout"))
        mail.outbox.clear()
        fp_resp = self.client.post(
            reverse("api_forgot_password"),
            data=json.dumps({"identifier": "9876543210"}),
            content_type="application/json",
        )
        self.assertEqual(fp_resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        fp_otp_match = re.search(r"verification code is:\s*(\d{6})", mail.outbox[0].body)
        self.assertIsNotNone(fp_otp_match)

        reset_otp_resp = self.client.post(
            reverse("api_reset_password_otp"),
            data=json.dumps(
                {
                    "identifier": "9876543210",
                    "code": fp_otp_match.group(1),
                    "new_password1": "OtpResetPass#2026",
                    "new_password2": "OtpResetPass#2026",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reset_otp_resp.status_code, 200)

        # Sign in with newly reset password
        new_login = self.client.post(
            reverse("api_login"),
            data=json.dumps({"identifier": "apiseller@buildback.test", "password": "OtpResetPass#2026"}),
            content_type="application/json",
        )
        self.assertEqual(new_login.status_code, 200)


def urllib_unquote_from_test(raw: str) -> str:
    from urllib.parse import unquote_plus
    return unquote_plus(raw)
