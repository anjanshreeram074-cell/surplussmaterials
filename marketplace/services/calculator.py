from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional

VEHICLE_DEFAULTS = {
    "bike": {
        "label": "Bike / Two-Wheeler",
        "per_km_rate": Decimal("12.00"),
        "min_fare": Decimal("60.00"),
    },
    "auto": {
        "label": "Auto / Three-Wheeler",
        "per_km_rate": Decimal("20.00"),
        "min_fare": Decimal("150.00"),
    },
    "mini-truck": {
        "label": "Mini-Truck",
        "per_km_rate": Decimal("35.00"),
        "min_fare": Decimal("400.00"),
    },
}


def _to_decimal(value, field_name: str) -> Decimal:
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value for {field_name}.") from exc
    if not dec.is_finite():
        raise ValueError(f"Invalid numeric value for {field_name}.")
    return dec


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class EstimateResult:
    vehicle: str
    vehicle_label: str
    quantity_needed: Decimal
    road_distance_km: Decimal
    per_km_rate: Decimal
    min_fare: Decimal
    material_cost: Decimal
    transport_cost: Decimal
    total_cost: Decimal
    new_unit_price: Decimal
    new_total_cost: Decimal
    savings_amount: Decimal
    savings_percent: Decimal
    verdict: str
    is_worth_buying: bool

    def to_dict(self) -> dict:
        data = asdict(self)
        for key, value in data.items():
            if isinstance(value, Decimal):
                data[key] = float(value)
        return data


def calculate_estimate(
    *,
    quantity_needed,
    available_quantity,
    listing_selling_price,
    listing_original_price,
    road_distance_km,
    vehicle: str = "auto",
    per_km_rate=None,
    min_fare=None,
    new_unit_price: Optional[object] = None,
) -> EstimateResult:
    """Compute material, transport, total cost, savings vs buying new, and verdict."""
    if vehicle not in VEHICLE_DEFAULTS:
        raise ValueError(f"Unsupported vehicle '{vehicle}'. Choose bike, auto, or mini-truck.")

    qty_needed = _to_decimal(quantity_needed, "quantity_needed")
    avail_qty = _to_decimal(available_quantity, "available_quantity")
    selling_total = _to_decimal(listing_selling_price, "listing_selling_price")
    original_total = _to_decimal(listing_original_price, "listing_original_price")
    distance = _to_decimal(road_distance_km, "road_distance_km")

    if qty_needed <= 0:
        raise ValueError("Quantity needed must be greater than zero.")
    if avail_qty <= 0:
        raise ValueError("Available quantity must be greater than zero.")
    if qty_needed > avail_qty:
        raise ValueError("Quantity needed cannot exceed available listing quantity.")
    if selling_total < 0 or original_total <= 0:
        raise ValueError("Listing prices must be valid positive amounts.")
    if distance < 0:
        raise ValueError("Distance cannot be negative.")

    defaults = VEHICLE_DEFAULTS[vehicle]
    rate = defaults["per_km_rate"] if per_km_rate in (None, "") else _to_decimal(per_km_rate, "per_km_rate")
    fare = defaults["min_fare"] if min_fare in (None, "") else _to_decimal(min_fare, "min_fare")
    if rate < 0 or fare < 0:
        raise ValueError("Transport rate and minimum fare cannot be negative.")

    if new_unit_price in (None, ""):
        effective_new_unit = original_total / avail_qty
    else:
        effective_new_unit = _to_decimal(new_unit_price, "new_unit_price")
        if effective_new_unit <= 0:
            raise ValueError("New price per unit must be greater than zero.")

    listing_unit_price = selling_total / avail_qty
    material_cost = _round_money(listing_unit_price * qty_needed)
    transport_cost = _round_money(max(fare, distance * rate))
    total_cost = _round_money(material_cost + transport_cost)

    new_total_cost = _round_money(effective_new_unit * qty_needed)
    savings_amount = _round_money(new_total_cost - total_cost)

    if new_total_cost > 0:
        savings_percent = ((savings_amount / new_total_cost) * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
    else:
        savings_percent = Decimal("0.0")

    is_worth_buying = savings_amount > Decimal("0.00")
    verdict = "Worth buying" if is_worth_buying else "Not worth it"

    return EstimateResult(
        vehicle=vehicle,
        vehicle_label=defaults["label"],
        quantity_needed=qty_needed.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        road_distance_km=distance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        per_km_rate=_round_money(rate),
        min_fare=_round_money(fare),
        material_cost=material_cost,
        transport_cost=transport_cost,
        total_cost=total_cost,
        new_unit_price=_round_money(effective_new_unit),
        new_total_cost=new_total_cost,
        savings_amount=savings_amount,
        savings_percent=savings_percent,
        verdict=verdict,
        is_worth_buying=is_worth_buying,
    )
