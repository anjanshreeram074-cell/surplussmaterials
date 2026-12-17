from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from marketplace.models import Location, Material, MaterialImage, User

DEMO_LISTINGS = [
    {
        "seller_email": "arjun@buildback.demo",
        "name": "Kajaria Matte Porcelain Tiles 2x2 ft",
        "category": Material.CATEGORY_TILES,
        "quantity": Decimal("120.00"),
        "unit": "sq.ft",
        "original_price": Decimal("9600.00"),
        "selling_price": Decimal("4800.00"),
        "condition": Material.CONDITION_UNUSED,
        "lat": Decimal("12.978400"),
        "lng": Decimal("77.640800"),
        "address": "Indiranagar 100ft Rd, Bengaluru",
        "images": [],
    },
    {
        "seller_email": "arjun@buildback.demo",
        "name": "UltraTech OPC 53 Grade Cement",
        "category": Material.CATEGORY_CEMENT,
        "quantity": Decimal("18.00"),
        "unit": "bags",
        "original_price": Decimal("7560.00"),
        "selling_price": Decimal("5400.00"),
        "condition": Material.CONDITION_UNUSED,
        "lat": Decimal("12.935200"),
        "lng": Decimal("77.624500"),
        "address": "Koramangala 4th Block, Bengaluru",
        "images": [],
    },
    {
        "seller_email": "meera@buildback.demo",
        "name": "Wire-Cut Red Clay Bricks (Pallet)",
        "category": Material.CATEGORY_BRICKS,
        "quantity": Decimal("650.00"),
        "unit": "pieces",
        "original_price": Decimal("6500.00"),
        "selling_price": Decimal("3900.00"),
        "condition": Material.CONDITION_UNUSED,
        "lat": Decimal("12.998200"),
        "lng": Decimal("77.552900"),
        "address": "Rajajinagar Industrial Estate, Bengaluru",
        "images": [],
    },
    {
        "seller_email": "meera@buildback.demo",
        "name": "JSW Fe550D 12mm TMT Rebar Bundles",
        "category": Material.CATEGORY_STEEL,
        "quantity": Decimal("240.00"),
        "unit": "kg",
        "original_price": Decimal("16800.00"),
        "selling_price": Decimal("11200.00"),
        "condition": Material.CONDITION_UNUSED,
        "lat": Decimal("12.914100"),
        "lng": Decimal("77.638700"),
        "address": "HSR Layout Sector 2, Bengaluru",
        "images": [],
    },
    {
        "seller_email": "arjun@buildback.demo",
        "name": "Astral CPVC 1-inch Plumbing Pipes",
        "category": Material.CATEGORY_PIPES,
        "quantity": Decimal("45.00"),
        "unit": "meters",
        "original_price": Decimal("5400.00"),
        "selling_price": Decimal("3100.00"),
        "condition": Material.CONDITION_OPENED,
        "lat": Decimal("13.028500"),
        "lng": Decimal("77.589600"),
        "address": "Hebbal Ring Road, Bengaluru",
        "images": [],
    },
    {
        "seller_email": "meera@buildback.demo",
        "name": "Marine Grade BWP Plywood Sheets 18mm",
        "category": Material.CATEGORY_OTHER,
        "quantity": Decimal("10.00"),
        "unit": "pieces",
        "original_price": Decimal("18000.00"),
        "selling_price": Decimal("11500.00"),
        "condition": Material.CONDITION_UNUSED,
        "lat": Decimal("12.959200"),
        "lng": Decimal("77.697400"),
        "address": "Marathahalli Outer Ring Rd, Bengaluru",
        "images": [],
    },
]


class Command(BaseCommand):
    help = "Seed demo users and nearby surplus listings for local preview."

    @transaction.atomic
    def handle(self, *args, **options):
        seller1, _ = User.objects.get_or_create(
            email="arjun@buildback.demo",
            defaults={
                "name": "Arjun Studio Builds",
                "phone": "+91 98450 11223",
                "role": User.ROLE_SELLER,
            },
        )
        if not seller1.has_usable_password():
            seller1.set_password("DemoPass#123")
            seller1.save(update_fields=["password"])

        seller2, _ = User.objects.get_or_create(
            email="meera@buildback.demo",
            defaults={
                "name": "Meera Contractors",
                "phone": "+91 98450 44556",
                "role": User.ROLE_SELLER,
            },
        )
        if not seller2.has_usable_password():
            seller2.set_password("DemoPass#123")
            seller2.save(update_fields=["password"])

        buyer, _ = User.objects.get_or_create(
            email="buyer@buildback.demo",
            defaults={
                "name": "Riya Homeowner",
                "phone": "+91 98450 77889",
                "role": User.ROLE_BUYER,
            },
        )
        if not buyer.has_usable_password():
            buyer.set_password("DemoPass#123")
            buyer.save(update_fields=["password"])

        sellers = {seller1.email: seller1, seller2.email: seller2}
        created_count = 0

        for entry in DEMO_LISTINGS:
            seller = sellers[entry["seller_email"]]
            mat, created = Material.objects.get_or_create(
                seller=seller,
                name=entry["name"],
                defaults={
                    "category": entry["category"],
                    "quantity": entry["quantity"],
                    "unit": entry["unit"],
                    "original_price": entry["original_price"],
                    "selling_price": entry["selling_price"],
                    "condition": entry["condition"],
                    "status": Material.STATUS_AVAILABLE,
                },
            )
            if created:
                created_count += 1
                for idx, url in enumerate(entry["images"]):
                    MaterialImage.objects.create(material=mat, image_url=url, position=idx)
                Location.objects.update_or_create(
                    owner_type=Location.OWNER_MATERIAL,
                    owner_id=mat.id,
                    defaults={
                        "lat": entry["lat"],
                        "lng": entry["lng"],
                        "address": entry["address"],
                    },
                )
            elif mat.images.filter(image_url__contains="images.unsplash.com").exists() or mat.images.filter(image_url__startswith="/static/images/materials/").exists():
                mat.images.all().delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {created_count} new demo listings (total available: {Material.objects.filter(status='available').count()})."
            )
        )
