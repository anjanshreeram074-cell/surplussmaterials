from decimal import Decimal

import re

from django.contrib.auth import authenticate
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from marketplace.forms import LoginForm, RegisterForm
from marketplace.models import DistanceCache, Location, Material, MaterialImage, User


class UserAuthTests(TestCase):
    def setUp(self):
        cache.clear()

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
        self.assertEqual(user.role, User.ROLE_BUYER)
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

        mixed_case_form = LoginForm(data={"email": "  BUYER@Example.COM ", "password": "ValidPassword#1"})
        self.assertTrue(mixed_case_form.is_valid(), mixed_case_form.errors)
        self.assertEqual(mixed_case_form.get_user().email, "buyer@example.com")

        phone_form = LoginForm(data={"email": "+91 98765 43211", "password": "ValidPassword#1"})
        self.assertTrue(phone_form.is_valid(), phone_form.errors)
        self.assertEqual(phone_form.get_user().email, "buyer@example.com")

        local_phone_form = LoginForm(data={"email": "9876543211", "password": "ValidPassword#1"})
        self.assertTrue(local_phone_form.is_valid(), local_phone_form.errors)
        self.assertEqual(local_phone_form.get_user().email, "buyer@example.com")

        bad_phone_login = LoginForm(data={"email": "9876543211", "password": "wrong"})
        self.assertFalse(bad_phone_login.is_valid())

        login_resp = self.client.get(reverse("login"))
        self.assertIn("no-store", login_resp.headers.get("Cache-Control", ""))

    @override_settings(ALLOWED_HOSTS=["localhost", "testserver"])
    def test_login_rate_limits_repeated_failures(self):
        User.objects.create_user(
            email="locked@example.com",
            name="Test User",
            phone="9876543212",
            password="ValidPassword#1",
            role=User.ROLE_BUYER,
        )
        for _ in range(5):
            resp = self.client.post(
                reverse("login"),
                data={"email": "locked@example.com", "password": "wrong-password"},
            )
            self.assertEqual(resp.status_code, 200)

        blocked = self.client.post(
            reverse("login"),
            data={"email": "locked@example.com", "password": "ValidPassword#1"},
        )
        self.assertEqual(blocked.status_code, 429)

    def test_register_form_rejects_unsafe_phone_characters(self):
        form = RegisterForm(
            data={
                "name": "Bad Phone User",
                "phone": "9876543210<script>",
                "email": "badphone@example.com",
                "password1": "StrongPass#2026",
                "password2": "StrongPass#2026",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("phone", form.errors)

    @override_settings(
        ALLOWED_HOSTS=["localhost", "testserver"],
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_forgot_password_reset_flow_and_rate_limit(self):
        user = User.objects.create_user(
            email="resetme@example.com",
            name="Reset User",
            phone="9876543214",
            password="OldPassword#2026",
            role=User.ROLE_BUYER,
        )

        login_get = self.client.get(reverse("login"))
        self.assertContains(login_get, reverse("password_reset"))

        # Unknown email gives the exact same redirect (no account enumeration)
        anon_resp = self.client.post(
            reverse("password_reset"),
            data={"email": "nobody@example.com"},
        )
        self.assertRedirects(anon_resp, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

        # Known email sends reset link
        reset_resp = self.client.post(
            reverse("password_reset"),
            data={"email": "resetme@example.com"},
        )
        self.assertRedirects(reset_resp, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        match = re.search(r"(/reset/[^/\s]+/[^/\s]+/)", body)
        self.assertIsNotNone(match, body)
        confirm_url = match.group(1)

        # Confirm page redirects token URL to set-password session URL
        confirm_get = self.client.get(confirm_url, follow=True)
        self.assertEqual(confirm_get.status_code, 200)
        set_pw_url = confirm_get.request["PATH_INFO"]

        post_new = self.client.post(
            set_pw_url,
            data={
                "new_password1": "BrandNewPass#2026",
                "new_password2": "BrandNewPass#2026",
            },
        )
        self.assertRedirects(post_new, reverse("password_reset_complete"))

        user.refresh_from_db()
        self.assertIsNone(authenticate(username="resetme@example.com", password="OldPassword#2026"))
        self.assertIsNotNone(authenticate(username="resetme@example.com", password="BrandNewPass#2026"))

        # Token cannot be reused after password update
        reuse_resp = self.client.get(confirm_url, follow=True)
        self.assertContains(reuse_resp, "invalid or expired")

        # Rate limit blocks after 5 total requests within window
        for _ in range(3):
            self.client.post(reverse("password_reset"), data={"email": "nobody@example.com"})
        throttled = self.client.post(reverse("password_reset"), data={"email": "nobody@example.com"})
        self.assertEqual(throttled.status_code, 429)

        # Password reset confirmation POST is also rate limited after 5 attempts on UID
        for _ in range(5):
            self.client.post(confirm_url, data={"new_password1": "Abc#123456", "new_password2": "Abc#123456"})
        confirm_throttled = self.client.post(
            confirm_url, data={"new_password1": "Abc#123456", "new_password2": "Abc#123456"}
        )
        self.assertEqual(confirm_throttled.status_code, 429)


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
