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
