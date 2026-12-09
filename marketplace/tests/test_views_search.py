import io
import json
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from marketplace.forms import MaterialForm
from marketplace.models import Location, Material, MaterialImage, User
from marketplace.services.cloudinary_service import validate_uploaded_images
from marketplace.services.distance import RoadDistance
from marketplace.services.search import search_materials


def make_test_image(name="tile.png", size=(16, 16), fmt="PNG", content_type="image/png"):
    buf = io.BytesIO()
    Image.new("RGB", size, color=(185, 138, 82)).save(buf, format=fmt)
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type=content_type)


class SearchAndViewsTests(TestCase):
    def setUp(self):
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
    def test_all_pages_render_and_sell_flow_works(self):
        for name, kwargs in [
            ("home", {}),
            ("browse", {}),
            ("login", {}),
            ("register", {}),
            ("detail", {"pk": self.near_mat.id}),
        ]:
            resp = self.client.get(reverse(name, kwargs=kwargs))
            self.assertEqual(resp.status_code, 200, f"Failed GET {name}")

        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(reverse("sell")).status_code, 200)
        self.assertEqual(self.client.get(reverse("my_listings")).status_code, 200)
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
                    "images": [make_test_image()],
                },
            )
        self.assertEqual(post_resp.status_code, 302)
        created = Material.objects.get(name="Surplus Granite Slabs")
        self.assertEqual(created.images.count(), 1)
        self.assertIsNotNone(created.get_location())

    @override_settings(ALLOWED_HOSTS=["localhost", "testserver"], GOOGLE_MAPS_SERVER_API_KEY="")
    def test_browse_uses_category_matched_fallback_image_when_no_photo_attached(self):
        self.assertEqual(
            self.near_mat.display_image_url,
            "https://res.cloudinary.com/demo/image/upload/tiles.jpg",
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
        self.assertTrue(pipes_mat.display_image_url.endswith("/images/materials/cpvc-plumbing-pipes.jpg"))

        resp = self.client.get(reverse("browse"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "/images/materials/cpvc-plumbing-pipes.jpg")
