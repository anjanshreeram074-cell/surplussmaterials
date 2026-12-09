from decimal import Decimal

from django.contrib.auth import authenticate
from django.test import TestCase, override_settings
from django.urls import reverse

from marketplace.forms import LoginForm, RegisterForm
from marketplace.models import DistanceCache, Location, Material, MaterialImage, User


class UserAuthTests(TestCase):
    def test_register_form_creates_hashed_user_without_role_selection(self):
        form = RegisterForm(
            data={
                "name": "Aarav Mehta",
                "phone": "+91 9876543210",
                "email": "Aarav@Example.com",
                "password1": "StrongPass#2026",
                "password2": "StrongPass#2026",
            }
        )
        self.assertNotIn("role", form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.email, "aarav@example.com")
        self.assertNotEqual(user.password, "StrongPass#2026")
        self.assertIsNotNone(authenticate(username="aarav@example.com", password="StrongPass#2026"))

    @override_settings(ALLOWED_HOSTS=["localhost", "testserver"])
    def test_register_redirects_to_choose_role_then_updates_user_choice(self):
        resp = self.client.post(
            reverse("register"),
            data={
                "name": "Neha Rao",
                "phone": "+91 9876543219",
                "email": "neha@example.com",
                "password1": "StrongPass#2026",
                "password2": "StrongPass#2026",
            },
        )
        self.assertRedirects(resp, reverse("choose_role"))

        user = User.objects.get(email="neha@example.com")
        choose_get = self.client.get(reverse("choose_role"))
        self.assertEqual(choose_get.status_code, 200)

        choose_sell = self.client.post(reverse("choose_role"), data={"role": User.ROLE_SELLER})
        self.assertRedirects(choose_sell, reverse("sell"))
        user.refresh_from_db()
        self.assertTrue(user.is_seller)

        choose_buy = self.client.post(reverse("choose_role"), data={"role": User.ROLE_BUYER})
        self.assertRedirects(choose_buy, reverse("browse"))
        user.refresh_from_db()
        self.assertTrue(user.is_buyer)

    def test_choose_role_requires_authentication(self):
        resp = self.client.get(reverse("choose_role"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp.url)

    def test_login_form_rejects_bad_password(self):
        User.objects.create_user(
            email="buyer@example.com",
            name="Priya Nair",
            phone="9876543211",
            password="ValidPassword#1",
            role=User.ROLE_BUYER,
        )
        bad_form = LoginForm(data={"email": "buyer@example.com", "password": "wrong"})
        self.assertFalse(bad_form.is_valid())

        good_form = LoginForm(data={"email": "buyer@example.com", "password": "ValidPassword#1"})
        self.assertTrue(good_form.is_valid(), good_form.errors)
        self.assertEqual(good_form.get_user().role, User.ROLE_BUYER)


class MarketplaceModelsTests(TestCase):
    def test_material_location_image_and_cache_creation(self):
        seller = User.objects.create_user(
            email="seller@example.com",
            name="Rohan Builders",
            phone="9876501234",
            password="SellerPass#2026",
            role=User.ROLE_SELLER,
        )
        material = Material.objects.create(
            seller=seller,
            name="Porcelain Floor Tiles",
            category=Material.CATEGORY_TILES,
            quantity=Decimal("50.00"),
            unit="sq.ft",
            original_price=Decimal("4500.00"),
            selling_price=Decimal("2500.00"),
            condition=Material.CONDITION_UNUSED,
        )
        MaterialImage.objects.create(
            material=material,
            image_url="https://res.cloudinary.com/demo/image/upload/sample.jpg",
            position=0,
        )
        loc = Location.objects.create(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=material.id,
            lat=Decimal("12.971600"),
            lng=Decimal("77.594600"),
            address="Indiranagar, Bengaluru",
        )
        cache = DistanceCache.objects.create(
            origin_lat=Decimal("12.9716"),
            origin_lng=Decimal("77.5946"),
            dest_lat=Decimal("12.9352"),
            dest_lng=Decimal("77.6245"),
            km=Decimal("5.40"),
            minutes=18,
        )
        self.assertEqual(material.unit_selling_price, Decimal("50.00"))
        self.assertEqual(material.get_location(), loc)
        self.assertEqual(cache.minutes, 18)
