import io
import json
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from marketplace.forms import MaterialForm
from marketplace.models import Location, Material, MaterialImage, User
from marketplace.services.cloudinary_service import upload_material_image, validate_uploaded_images
from marketplace.services.distance import RoadDistance
from marketplace.services.search import search_materials


def make_test_image(name="tile.png", size=(16, 16), fmt="PNG", content_type="image/png"):
    buf = io.BytesIO()
    Image.new("RGB", size, color=(185, 138, 82)).save(buf, format=fmt)
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type=content_type)


class SearchAndViewsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.seller = User.objects.create_user(
            email="seller@buildback.test",
            name="Vikram Studio",
            phone="9876543210",
            password="Password#123",
            role=User.ROLE_SELLER,
        )
        self.other_user = User.objects.create_user(
            email="other@buildback.test",
            name="Other Buyer",
            phone="9876543211",
            password="Password#123",
            role=User.ROLE_BUYER,
        )

        # Near listing (~4 km from MG Road 12.9756, 77.6066)
        self.near_mat = Material.objects.create(
            seller=self.seller,
            name="Kajaria Ceramic Tiles",
            category=Material.CATEGORY_TILES,
            quantity=Decimal("40.00"),
            unit="sq.ft",
            original_price=Decimal("4000.00"),
            selling_price=Decimal("2000.00"),
            condition=Material.CONDITION_UNUSED,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=self.near_mat.id,
            lat=Decimal("12.978400"),
            lng=Decimal("77.640800"),
            address="Indiranagar, Bengaluru",
        )
        MaterialImage.objects.create(
            material=self.near_mat,
            image_url="https://res.cloudinary.com/demo/image/upload/tiles.jpg",
            position=0,
        )

        # Far listing (~55 km away -> outside 20 km radius)
        self.far_mat = Material.objects.create(
            seller=self.seller,
            name="Far Cement Bags",
            category=Material.CATEGORY_CEMENT,
            quantity=Decimal("20.00"),
            unit="bags",
            original_price=Decimal("8000.00"),
            selling_price=Decimal("5000.00"),
            condition=Material.CONDITION_UNUSED,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=self.far_mat.id,
            lat=Decimal("12.480000"),
            lng=Decimal("77.606600"),
            address="Far Town",
        )

    @override_settings(GOOGLE_MAPS_SERVER_API_KEY="")
    def test_search_within_20km_filters_far_and_applies_keyword_category(self):
        page_obj, total = search_materials(
            lat=12.9756,
            lng=77.6066,
            keyword="Tiles",
            category=Material.CATEGORY_TILES,
            sort="distance",
        )
        self.assertEqual(total, 1)
        self.assertEqual(page_obj.object_list[0].material.id, self.near_mat.id)
        self.assertLessEqual(page_obj.object_list[0].straight_km, 20.0)

    def test_calculator_endpoint_returns_estimate_json(self):
        self.client.force_login(self.other_user)
        with patch(
            "marketplace.views.get_road_distance",
            return_value=RoadDistance(km=4.5, minutes=14, source="distance_matrix"),
        ):
            resp = self.client.post(
                reverse("calculator_estimate"),
                data=json.dumps(
                    {
                        "material_id": self.near_mat.id,
                        "quantity_needed": 20,
                        "vehicle": "bike",
                        "buyer_lat": 12.9756,
                        "buyer_lng": 77.6066,
                    }
                ),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["estimate"]["material_cost"], 1000.0)
        self.assertEqual(body["estimate"]["transport_cost"], 60.0)
        self.assertEqual(body["estimate"]["verdict"], "Worth buying")

    def test_calculator_endpoint_rejects_invalid_quantity(self):
        self.client.force_login(self.other_user)
        with patch(
            "marketplace.views.get_road_distance",
            return_value=RoadDistance(km=4.5, minutes=14, source="haversine_fallback"),
        ):
            resp = self.client.post(
                reverse("calculator_estimate"),
                data=json.dumps({"material_id": self.near_mat.id, "quantity_needed": 999}),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["ok"])

    def test_calculator_rejects_sold_material(self):
        self.near_mat.status = Material.STATUS_SOLD
        self.near_mat.save(update_fields=["status"])
        self.client.force_login(self.other_user)
        resp = self.client.post(
            reverse("calculator_estimate"),
            data=json.dumps({"material_id": self.near_mat.id, "quantity_needed": 5}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["ok"])

    def test_image_validation_and_material_form(self):
        valid = make_test_image()
        self.assertEqual(len(validate_uploaded_images([valid])), 1)

        with self.assertRaises(ValidationError):
            validate_uploaded_images([])

        with self.assertRaises(ValidationError):
            validate_uploaded_images([make_test_image(f"img{i}.png") for i in range(6)])

        bad_file = SimpleUploadedFile("bad.txt", b"not-an-image", content_type="text/plain")
        with self.assertRaises(ValidationError):
            validate_uploaded_images([bad_file])

        bad_form = MaterialForm(
            data={
                "name": "Steel Rebar 12mm",
                "category": Material.CATEGORY_STEEL,
                "quantity": "150",
                "unit": "kg",
                "original_price": "10000",
                "selling_price": "7000",
                "condition": Material.CONDITION_UNUSED,
                "lat": "12.975600",
                "lng": "77.606600",
                "address": "MG Road",
            }
        )
        self.assertFalse(bad_form.is_valid())
        self.assertIn("confirm_actual_photos", bad_form.errors)

        form = MaterialForm(
            data={
                "name": "Steel Rebar 12mm",
                "category": Material.CATEGORY_STEEL,
                "quantity": "150",
                "unit": "kg",
                "original_price": "10000",
                "selling_price": "7000",
                "condition": Material.CONDITION_UNUSED,
                "lat": "12.975600",
                "lng": "77.606600",
                "address": "MG Road",
                "confirm_actual_photos": True,
                "confirm_site_authorization": True,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_owner_permissions_for_mark_sold_and_delete(self):
        self.client.force_login(self.other_user)
        resp_forbidden = self.client.post(reverse("mark_sold", args=[self.near_mat.id]))
        self.assertEqual(resp_forbidden.status_code, 404)

        self.client.force_login(self.seller)
        resp_sold = self.client.post(reverse("mark_sold", args=[self.near_mat.id]))
        self.assertEqual(resp_sold.status_code, 302)
        self.near_mat.refresh_from_db()
        self.assertEqual(self.near_mat.status, Material.STATUS_SOLD)

        resp_del = self.client.post(reverse("delete_material", args=[self.near_mat.id]))
        self.assertEqual(resp_del.status_code, 302)
        self.assertFalse(Material.objects.filter(id=self.near_mat.id).exists())
        self.assertFalse(
            Location.objects.filter(owner_type=Location.OWNER_MATERIAL, owner_id=self.near_mat.id).exists()
        )

    @override_settings(ALLOWED_HOSTS=["localhost", "testserver"], GOOGLE_MAPS_SERVER_API_KEY="")
    def test_login_required_for_home_browse_detail_sell_and_calculator(self):
        for route_name, kwargs in [
            ("home", {}),
            ("browse", {}),
            ("detail", {"pk": self.near_mat.id}),
            ("sell", {}),
            ("my_listings", {}),
        ]:
            resp = self.client.get(reverse(route_name, kwargs=kwargs))
            self.assertEqual(resp.status_code, 302, f"Expected redirect for anon {route_name}")
            self.assertIn(reverse("login"), resp.url)

        browse_ajax = self.client.get(
            reverse("browse"),
            {"format": "json"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(browse_ajax.status_code, 401)
        self.assertFalse(browse_ajax.json()["ok"])

        calc_resp = self.client.post(
            reverse("calculator_estimate"),
            data=json.dumps({"material_id": self.near_mat.id, "quantity_needed": 1}),
            content_type="application/json",
        )
        self.assertEqual(calc_resp.status_code, 401)
        self.assertFalse(calc_resp.json()["ok"])

    @override_settings(ALLOWED_HOSTS=["localhost", "testserver"], GOOGLE_MAPS_SERVER_API_KEY="")
    def test_all_pages_render_and_sell_flow_works(self):
        for name in ("login", "register"):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200, f"Failed GET {name}")
            self.assertIn("Content-Security-Policy", resp.headers)
            self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertNotContains(resp, "unsplash.com")
            self.assertNotContains(resp, "/static/images/materials/")

        self.client.force_login(self.seller)
        home_resp = self.client.get(reverse("home"))
        self.assertEqual(home_resp.status_code, 200)
        self.assertNotContains(home_resp, "unsplash.com")
        self.assertNotContains(home_resp, "/static/images/materials/")
        self.assertEqual(self.client.get(reverse("browse")).status_code, 200)
        self.assertEqual(self.client.get(reverse("detail", args=[self.near_mat.id])).status_code, 200)
        self.assertEqual(self.client.get(reverse("sell")).status_code, 200)
        dash_resp = self.client.get(reverse("my_listings"))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertEqual(dash_resp.context["dashboard"]["active_count"], 2)
        self.assertEqual(self.client.get(reverse("edit_material", args=[self.near_mat.id])).status_code, 200)

        with patch(
            "marketplace.views.upload_material_image",
            return_value="https://res.cloudinary.com/demo/image/upload/new-tile.jpg",
        ):
            post_resp = self.client.post(
                reverse("sell"),
                data={
                    "name": "Surplus Granite Slabs",
                    "category": Material.CATEGORY_TILES,
                    "quantity": "25",
                    "unit": "sq.ft",
                    "original_price": "5000",
                    "selling_price": "2600",
                    "condition": Material.CONDITION_UNUSED,
                    "lat": "12.975600",
                    "lng": "77.606600",
                    "address": "MG Road, Bengaluru",
                    "confirm_actual_photos": "on",
                    "confirm_site_authorization": "on",
                    "images": [make_test_image()],
                },
            )
        self.assertEqual(post_resp.status_code, 302)
        created = Material.objects.get(name="Surplus Granite Slabs")
        self.assertEqual(created.images.count(), 1)
        self.assertIsNotNone(created.get_location())

    @override_settings(ALLOWED_HOSTS=["localhost", "testserver"], GOOGLE_MAPS_SERVER_API_KEY="")
    def test_browse_uses_category_placeholder_when_no_photo_attached(self):
        self.assertEqual(
            self.near_mat.display_image_url,
            "https://res.cloudinary.com/demo/image/upload/c_fill,ar_4:3,f_auto,q_auto/tiles.jpg",
        )
        pipes_mat = Material.objects.create(
            seller=self.seller,
            name="Unused CPVC Pipe Lot",
            category=Material.CATEGORY_PIPES,
            quantity=Decimal("30.00"),
            unit="meters",
            original_price=Decimal("4000.00"),
            selling_price=Decimal("2200.00"),
            condition=Material.CONDITION_UNUSED,
        )
        Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=pipes_mat.id,
            lat=Decimal("12.976000"),
            lng=Decimal("77.610000"),
            address="MG Road, Bengaluru",
        )
        self.assertEqual(pipes_mat.display_image_url, "")

        self.client.force_login(self.other_user)
        resp = self.client.get(reverse("browse"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "category-placeholder--pipes")
        self.assertContains(resp, "No photo yet")
        self.assertNotContains(resp, "/static/images/materials/")

    @override_settings(DEBUG=True, CLOUDINARY_CLOUD_NAME="", CLOUDINARY_API_KEY="", CLOUDINARY_API_SECRET="")
    def test_local_upload_derives_safe_extension_from_verified_image_format(self):
        import tempfile
        from pathlib import Path

        disguised_png = make_test_image(name="evil.html", fmt="PNG", content_type="image/png")
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir):
                url = upload_material_image(disguised_png)
                self.assertTrue(url.endswith(".png"))
                saved_files = list((Path(tmpdir) / "materials").iterdir())
                self.assertEqual(len(saved_files), 1)
                self.assertEqual(saved_files[0].suffix, ".png")

    @override_settings(
        DEBUG=False,
        ALLOW_LOCAL_MEDIA=True,
        CLOUDINARY_CLOUD_NAME="",
        CLOUDINARY_API_KEY="",
        CLOUDINARY_API_SECRET="",
    )
    def test_allow_local_media_serves_and_saves_in_production_without_cloudinary(self):
        import tempfile

        img = make_test_image(name="site_brick.png", fmt="PNG", content_type="image/png")
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir):
                url = upload_material_image(img)
                self.assertTrue(url.startswith("/media/materials/"))
                resp = self.client.get(url)
                try:
                    self.assertEqual(resp.status_code, 200)
                finally:
                    resp.close()
